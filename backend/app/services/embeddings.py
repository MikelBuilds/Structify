"""Embedding provider boundary. Text never leaves the configured endpoint."""
import json
import math
import os
from urllib.request import Request, urlopen


class Embeddings:
    def __init__(self):
        self.provider = os.getenv("EMBEDDING_PROVIDER", "ollama")
        self.model = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
        self.dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", "768"))
        self.url = os.getenv("EMBEDDING_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        self.space = f"{self.provider}/{self.model}/{self.dimensions}"

    def embed(self, texts, *, query=False):
        prefix = ""
        if self.model.split(":")[0] == "nomic-embed-text":
            prefix = "search_query: " if query else "search_document: "
        payload = {"model": self.model, "input": [prefix + t for t in texts]}
        headers = {"Content-Type": "application/json"}
        if self.provider == "ollama":
            path = "/api/embed"
            payload["truncate"] = False
        elif self.provider == "openai_compatible":
            path = "/embeddings"
            if key := os.getenv("EMBEDDING_API_KEY"):
                headers["Authorization"] = f"Bearer {key}"
        else:
            raise ValueError("Unknown embedding provider")
        req = Request(self.url + path, data=json.dumps(payload).encode(), headers=headers)
        with urlopen(req, timeout=90) as response:
            data = json.load(response)
        if self.provider == "ollama":
            vectors = data["embeddings"]
        else:
            vectors = [item["embedding"] for item in sorted(data["data"], key=lambda x: x["index"])]
        if len(vectors) != len(texts):
            raise ValueError("Embedding count mismatch")
        for vector in vectors:
            if len(vector) != self.dimensions or not all(math.isfinite(x) for x in vector) or not any(vector):
                raise ValueError("Invalid embedding vector")
        return vectors
