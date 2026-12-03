from sqlalchemy import Column, Integer, ForeignKey, Date, Numeric, String, Text, DateTime
from sqlalchemy.dialects.postgresql import JSONB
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
