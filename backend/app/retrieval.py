from typing import Annotated
from urllib.error import URLError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Document, IndexJob
from app.services.retrieval import queue_index, search

router = APIRouter(prefix="/retrieval")


class SearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    top_k: int = Field(5, ge=1, le=100)
    min_score: float = Field(0.65, ge=-1, le=1)
    document_ids: list[Annotated[int, Field(gt=0)]] | None = Field(None, max_length=1000)


@router.post("/search")
def search_documents(request: SearchRequest, db: Session = Depends(get_db)):
    try:
        return {"results": search(db, request.query, request.document_ids, request.top_k, request.min_score)}
    except (URLError, TimeoutError, SQLAlchemyError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Retrieval unavailable. Check pgvector and the embedding provider.") from exc


@router.post("/documents/{document_id}/index", status_code=202)
def reindex(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id, with_for_update=True)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    if doc.status != "completed":
        raise HTTPException(409, "Document extraction must complete first.")
    queue_index(db, document_id)
    db.commit()
    return {"document_id": document_id, "status": "queued"}


@router.get("/documents/{document_id}/index")
def index_status(document_id: int, db: Session = Depends(get_db)):
    if db.get(Document, document_id) is None:
        raise HTTPException(404, "Document not found.")
    job = db.get(IndexJob, document_id)
    return {"document_id": document_id, "status": job.status if job else "not_indexed",
            "error": job.error if job else None}
