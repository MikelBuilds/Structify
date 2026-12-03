
import logging

from sqlalchemy import text, update
from sqlalchemy.exc import SQLAlchemyError
from app.services.retrieval import prepare_vectors
from app.database.connection import Base, engine
from app.database.models import Document, ProcessingJob


def initialize_database():
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(437210921)"))
        Base.metadata.create_all(bind=connection)
        try:
            with connection.begin_nested():
                prepare_vectors(connection)
        except SQLAlchemyError as exc:
            logging.getLogger(__name__).warning("pgvector setup unavailable (%s). Retrieval requires pgvector in public.", type(exc).__name__)
        # create_all does not add columns to an existing table.
        connection.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS error_message TEXT"))
        connection.execute(text("ALTER TABLE documents ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ"))
        connection.execute(text("UPDATE documents SET updated_at = COALESCE(created_at, NOW()) WHERE updated_at IS NULL"))
        connection.execute(text("ALTER TABLE documents ALTER COLUMN updated_at SET DEFAULT NOW()"))
        connection.execute(text("ALTER TABLE documents ALTER COLUMN updated_at SET NOT NULL"))


def mark_interrupted(db):
    db.execute(update(Document).where(
        Document.status == "processing", ~Document.id.in_(db.query(ProcessingJob.document_id))
    ).values(
        status="failed", error_message="Processing interrupted by a server restart. Please upload again."
    ))
    db.commit()
