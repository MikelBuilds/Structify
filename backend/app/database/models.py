from sqlalchemy import Column, Integer, ForeignKey, LargeBinary, Index, CheckConstraint, Date, Numeric, String, Text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import deferred
from sqlalchemy.sql import func

from app.database.connection import Base


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)

    filename = Column(String, nullable=False)

    error_message = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    pdf_type = Column(String, nullable=False)

    processing_method = Column(String, nullable=False)

    status = Column(String, default="processing")

    raw_text = Column(Text, nullable=False)

    structured_json = Column(JSONB, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class Receipt(Base):
    __tablename__ = "purchase_receipts"

    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    merchant = Column(String, nullable=True)
    receipt_date = Column(Date, nullable=True)
    currency = Column(String(3), nullable=True)
    total_amount = Column(Numeric(24, 6), nullable=True)
    validation_status = Column(String, nullable=False)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued','processing','completed','failed','waiting_for_quota')"),
        Index("ix_processing_jobs_due", "status", "available_at"),
    )

    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    digest = Column(String(64), nullable=False, unique=True)
    original_pdf = deferred(Column(LargeBinary, nullable=False))
    status = Column(String, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    failures = Column(Integer, nullable=False, default=0)
    available_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Batch(Base):
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BatchDocument(Base):
    __tablename__ = "batch_documents"

    batch_id = Column(Integer, ForeignKey("batches.id", ondelete="CASCADE"), primary_key=True)
    position = Column(Integer, primary_key=True)
    filename = Column(String, nullable=False)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=True, index=True)
    upload_error = Column(String, nullable=True)

class DocumentPage(Base):
    __tablename__ = "document_pages"
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    page_number = Column(Integer, primary_key=True)
    text = Column(Text, nullable=False)


class IndexJob(Base):
    __tablename__ = "index_jobs"
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    status = Column(String, nullable=False, index=True)
    error = Column(Text)
