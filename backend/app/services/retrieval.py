"""Page-aware indexing and exact cosine search. No generation step."""
import json
import logging
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from sqlalchemy import select, text

from app.database.models import Document, DocumentPage, IndexJob, ProcessingJob
from app.services.embeddings import Embeddings
from app.services.extraction_service import extract_text

logger = logging.getLogger(__name__)


def prepare_vectors(conn):
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public"))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS document_chunks (
            document_id integer NOT NULL, page_number integer NOT NULL, ordinal integer NOT NULL,
            content text NOT NULL, space text NOT NULL, embedding public.vector NOT NULL,
            PRIMARY KEY (document_id, page_number, ordinal),
            FOREIGN KEY (document_id, page_number) REFERENCES document_pages ON DELETE CASCADE
        )
    """))


def chunks(value, size, overlap):
    if not 0 <= overlap < size:
        raise ValueError("Chunk overlap must be smaller than chunk size")
    value = value.strip()
    start = 0
    while start < len(value):
        end = min(start + size, len(value))
        if end < len(value):
            # Prefer paragraphs, then lines and words in the latter half of the window.
            for separator in ("\n\n", "\n", " "):
                boundary = value.rfind(separator, start + max(size // 2, overlap + 1), end)
                if boundary != -1:
                    end = boundary
                    break
        piece = value[start:end].strip()
        if piece:
            yield piece
        if end == len(value):
            break
        start = end - overlap
        # At a natural break, keep whole overlapping words where they fit.
        if value[end].isspace():
            while start < end and not value[start - 1].isspace() and not value[start].isspace():
                start += 1
            while start < len(value) and value[start].isspace():
                start += 1


def queue_index(db, document_id):
    job = db.get(IndexJob, document_id, with_for_update=True)
    if job is None:
        db.add(IndexJob(document_id=document_id, status="queued"))
    else:
        job.status, job.error = "queued", None


def store_pages(db, document_id, pages):
    # Keep unchanged pages and their vectors. Remove obsolete pages via the FK cascade.
    existing = {p.page_number: p for p in db.scalars(select(DocumentPage).where(
        DocumentPage.document_id == document_id))}
    for page in pages:
        number, content = page["page_number"], page["text"]
        previous = existing.pop(number, None)
        if previous is None:
            db.add(DocumentPage(document_id=document_id, page_number=number, text=content))
        else:
            previous.text = content
    for obsolete in existing.values():
        db.delete(obsolete)
    db.flush()


def backfill_pages(db, document_id):
    pdf = db.scalar(select(ProcessingJob.original_pdf).where(ProcessingJob.document_id == document_id))
    if pdf:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "source.pdf"
            path.write_bytes(pdf)
            return extract_text(str(path))["pages"]
    doc = db.get(Document, document_id)
    if doc.pdf_type == "scanned":
        parts = re.split(r"(?m)^----- PAGE ([1-9]\d*) -----\r?$", doc.raw_text)
        if len(parts) > 1 and not parts[0].strip():
            pages = [{"page_number": int(n), "text": s.strip()} for n, s in zip(parts[1::2], parts[2::2])]
            numbers = [p["page_number"] for p in pages]
            if numbers == sorted(set(numbers)):
                return pages
    raise ValueError("Original PDF or reliable page boundaries required")


def run_index_job(sessions):
    # The row lock is the claim. Disconnect/termination rolls back the index swap
    # and leaves the queued job recoverable without a second lease mechanism.
    with sessions.begin() as db:
        job = db.scalar(select(IndexJob).where(IndexJob.status == "queued")
                        .order_by(IndexJob.document_id).with_for_update(skip_locked=True).limit(1))
        if job is None:
            return False
        try:
            with db.begin_nested():
                query = select(DocumentPage).where(DocumentPage.document_id == job.document_id).order_by(DocumentPage.page_number)
                pages = db.scalars(query).all()
                if not pages:
                    store_pages(db, job.document_id, backfill_pages(db, job.document_id))
                    pages = db.scalars(query).all()
            with db.begin_nested():
                index_pages(db, job.document_id, pages, Embeddings())
        except Exception as exc:
            job.status = "failed"
            job.error = f"Indexing failed ({type(exc).__name__}). Check the source, provider and pgvector configuration."
            logger.warning("Index job %s failed (%s)", job.document_id, type(exc).__name__)
        else:
            job.status, job.error = "completed", None
        return True


def index_pages(db, document_id, pages, provider):
    size = int(os.getenv("RAG_CHUNK_SIZE", "1200"))
    overlap = int(os.getenv("RAG_CHUNK_OVERLAP", "150"))
    desired = {(p.page_number, i): content for p in pages
               for i, content in enumerate(chunks(p.text, size, overlap))}
    existing = {(r.page_number, r.ordinal): (r.content, r.space) for r in db.execute(text(
        "SELECT page_number, ordinal, content, space FROM document_chunks WHERE document_id=:id"
    ), {"id": document_id})}
    changed = [key for key, content in desired.items() if existing.get(key) != (content, provider.space)]
    for start in range(0, len(changed), 16):
        keys = changed[start:start + 16]
        vectors = provider.embed([desired[k] for k in keys])
        db.execute(text("""
            INSERT INTO document_chunks(document_id,page_number,ordinal,content,space,embedding)
            VALUES (:doc,:page,:ordinal,:content,:space,CAST(:vector AS public.vector))
            ON CONFLICT (document_id,page_number,ordinal) DO UPDATE SET
                content=EXCLUDED.content, space=EXCLUDED.space, embedding=EXCLUDED.embedding
        """), [dict(doc=document_id, page=p, ordinal=i, content=desired[p,i], space=provider.space,
                    vector=json.dumps(v)) for (p,i), v in zip(keys, vectors, strict=True)])
    stale = existing.keys() - desired.keys()
    if stale:
        db.execute(text("DELETE FROM document_chunks WHERE document_id=:id AND page_number=:p AND ordinal=:i"),
                   [dict(id=document_id, p=p, i=i) for p,i in stale])


def search(db, query, document_ids, top_k, min_score):
    provider = Embeddings()
    filters = "c.space=:space AND j.status='completed'"
    params = {"space": provider.space}
    if document_ids is not None:
        filters += " AND c.document_id=ANY(CAST(:ids AS integer[]))"
        params["ids"] = document_ids
    source = "FROM document_chunks c JOIN index_jobs j USING(document_id) JOIN documents d ON d.id=c.document_id"
    if not db.scalar(text(f"SELECT EXISTS(SELECT 1 {source} WHERE {filters})"), params):
        return []
    vector, = provider.embed([query], query=True)
    # SQL can reorder WHERE predicates. Never compare vectors from different models or dimensions.
    distance = "(CASE WHEN c.space=:space THEN c.embedding OPERATOR(public.<=>) CAST(:vector AS public.vector) END)"
    return db.execute(text(f"""
        SELECT c.document_id, d.filename, c.page_number, c.ordinal AS chunk_number,
               c.content AS text, 1 - {distance} AS score
        {source} WHERE {filters} AND 1 - {distance} >= :threshold
        ORDER BY {distance}, c.document_id, c.page_number, c.ordinal LIMIT :k
    """), dict(params, vector=json.dumps(vector), threshold=min_score, k=top_k)).mappings().all()
