from contextlib import asynccontextmanager
import logging
from threading import Event, Thread

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import engine, get_db, SessionLocal
from app.database.schema import initialize_database, mark_interrupted
from app.crud.document_crud import (
    get_document, get_all_documents,
)
from app.database.models import ProcessingJob
from app.jobs import enqueue, worker_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    settings.validate()
    try:
        initialize_database()
        with SessionLocal() as db:
            mark_interrupted(db)
    except Exception:
        raise RuntimeError("Unable to initialize PostgreSQL. Check DATABASE_URL, SSL, connectivity and schema permissions.") from None
    stop = Event()
    worker = Thread(target=worker_loop, args=(stop,), name="pdf-worker", daemon=True)
    if settings.EMBEDDED_WORKER:
        worker.start()
    try:
        yield
    finally:
        stop.set()
        if worker.is_alive():
            worker.join(timeout=5)
        engine.dispose()


app = FastAPI(lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS,
                   allow_credentials=True, allow_methods=["GET", "POST"], allow_headers=["*"])


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ok"}


@app.post("/upload")
def upload_pdf(file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Maximum file size is 20 MB.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="File is not a valid PDF.")
    document = enqueue(db, filename, content)
    return {"message": "Document accepted", "task_id": document.id, "status": document.status}


@app.post("/jobs/{document_id}/retry")
def retry_document(document_id: int, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, document_id, with_for_update=True)
    if job is None:
        raise HTTPException(status_code=404, detail="No persistent job for this document.")
    if job.status == "failed":
        document = get_document(db, document_id)
        job.status = document.status = "queued"
        job.failures = 0
        job.available_at = func.now()
        document.error_message = None
        db.commit()
    return {"task_id": document_id, "status": job.status}


@app.get("/results/{document_id}")
def get_result(document_id: int, db: Session = Depends(get_db)):
    document = get_document(db, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"id": document.id, "filename": document.filename, "status": document.status,
            "created_at": document.created_at, "structured_data": document.structured_json,
            "can_retry": document.status == "failed" and db.get(ProcessingJob, document_id) is not None,
            "error_message": document.error_message, "updated_at": document.updated_at}


@app.get("/documents")
def list_documents(db: Session = Depends(get_db)):
    return get_all_documents(db)


@app.get("/pdf/{document_id}", deprecated=True)
def serve_pdf(document_id: int):
    raise HTTPException(status_code=410, detail="Original PDFs are private. Public downloads are disabled.")
