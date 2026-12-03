"""PostgreSQL-backed single-document queue. The document status mirrors the job for old clients."""
from datetime import timedelta
from hashlib import sha256
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import StatementError

from app.crud.document_crud import create_document, update_document
from app.database.connection import SessionLocal
from app.database.models import Document, ProcessingJob
from app.services.extraction_service import extract_text
from app.services.gemini_service import extract_invoice_data
from app.services.retrieval import run_index_job

logger = logging.getLogger(__name__)
LEASE_SECONDS = 90


def enqueue(db, filename, content):
    digest = sha256(content).hexdigest()
    # Serialize concurrent submissions of identical bytes, including the first insert.
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
               {"key": int.from_bytes(bytes.fromhex(digest[:16]), "big", signed=True)})
    existing = db.scalar(select(ProcessingJob.document_id).where(ProcessingJob.digest == digest))
    if existing is not None:
        return db.get(Document, existing)
    doc = create_document(db, filename, status="queued")
    db.add(ProcessingJob(document_id=doc.id, digest=digest, original_pdf=content, status="queued"))
    db.flush()
    return doc


def claim(sessions, lease_seconds):
    with sessions.begin() as db:
        job = db.scalar(select(ProcessingJob)
                        .where(ProcessingJob.status.in_(("queued", "processing", "waiting_for_quota")),
                               ProcessingJob.available_at <= func.now())
                        .order_by(ProcessingJob.available_at, ProcessingJob.document_id)
                        .with_for_update(skip_locked=True).limit(1))
        if job is None:
            return None
        job.status = "processing"
        job.attempts += 1
        job.available_at = func.now() + timedelta(seconds=lease_seconds)
        doc = db.get(Document, job.document_id)
        doc.status, doc.error_message = "processing", None
        return job.document_id, job.attempts, job.original_pdf


def renew_lease(stop, sessions, doc_id, attempt, seconds):
    while not stop.wait(seconds / 3):
        try:
            with sessions.begin() as db:
                renewed = db.execute(update(ProcessingJob).where(
                    ProcessingJob.document_id == doc_id, ProcessingJob.status == "processing",
                    ProcessingJob.attempts == attempt
                ).values(available_at=func.now() + timedelta(seconds=seconds)))
                if not renewed.rowcount:
                    return
        except Exception as exc:
            logger.warning("Lease renewal failed for job %s (%s)", doc_id, type(exc).__name__)


def retry_delay(error, attempt):
    # Gemini supplies google.rpc.RetryInfo with a delay in seconds for some 429s.
    delay = min(3600, 60 * 2 ** min(attempt - 1, 6))
    details = getattr(error, "details", None)
    if isinstance(details, dict):
        for item in details.get("error", {}).get("details", []):
            if isinstance(item, dict):
                value = item.get("retryDelay", "")
                if isinstance(value, str) and value.endswith("s"):
                    try:
                        delay = max(delay, float(value[:-1]))
                    except ValueError:
                        pass
    return delay


def run_one(sessions=SessionLocal, lease_seconds=LEASE_SECONDS):
    claimed = claim(sessions, lease_seconds)
    if claimed is None:
        return False
    doc_id, attempt, content = claimed
    stop = Event()
    heartbeat = Thread(target=renew_lease, args=(stop, sessions, doc_id, attempt, lease_seconds), daemon=True)
    heartbeat.start()
    try:
        stage = "PDF extraction"
        error = None
        try:
            with TemporaryDirectory(prefix="structify-work-") as directory:
                path = Path(directory) / "original.pdf"
                path.write_bytes(content)
                extracted = extract_text(str(path))
            stage = "Gemini processing"
            structured = extract_invoice_data(extracted["text"])
        except Exception as exc:
            error = exc

        with sessions.begin() as db:
            job = db.get(ProcessingJob, doc_id, with_for_update=True)
            # A worker that lost its lease cannot overwrite a newer worker's result.
            if job.status != "processing" or job.attempts != attempt:
                return True
            doc = db.get(Document, doc_id)
            if error is None:
                try:
                    # A rejected JSONB/text value must not leave a partial receipt or retry forever.
                    with db.begin_nested():
                        update_document(db, doc, extracted, structured)
                except StatementError as exc:
                    if getattr(exc, "connection_invalidated", False):
                        raise
                    stage, error = "Saving results", exc
                else:
                    job.status = "completed"
                    return True
            if stage == "Gemini processing" and getattr(error, "code", None) == 429:
                job.status = doc.status = "waiting_for_quota"
                job.available_at = func.now() + timedelta(seconds=retry_delay(error, attempt))
                doc.error_message = "Gemini quota reached. A retry is scheduled."
            else:
                job.failures += 1
                job.status = doc.status = "queued" if job.failures < 3 else "failed"
                job.available_at = func.now() + timedelta(seconds=10 * job.failures)
                doc.error_message = f"{stage} failed ({type(error).__name__})."
        return True
    finally:
        stop.set()
        heartbeat.join()


def poll_jobs(stop, process, name):
    while not stop.is_set():
        try:
            if process():
                continue
        except Exception as exc:
            logger.error("%s queue operation failed (%s)", name, type(exc).__name__)
        stop.wait(3)


def worker_loop(stop):
    indexer = Thread(target=poll_jobs, args=(stop, lambda: run_index_job(SessionLocal), "Index"),
                     name="index-worker", daemon=True)
    indexer.start()
    try:
        poll_jobs(stop, run_one, "Extraction")
    finally:
        stop.set()
        indexer.join(timeout=5)


if __name__ == "__main__":
    from app.config import settings
    from app.database.schema import initialize_database

    settings.validate()
    initialize_database()
    try:
        worker_loop(Event())
    except KeyboardInterrupt:
        pass
