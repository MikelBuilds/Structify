from sqlalchemy.orm import Session

from app.database.models import Document, Receipt
from app.services.receipt import PurchaseReceipt


def create_document(db: Session, filename: str):

    document = Document(
        filename=filename,
        pdf_type="",
        processing_method="",
        status="processing",
        raw_text="",
        structured_json={}
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    return document


def get_document(db: Session, document_id: int):

    return (
        db.query(Document)
        .filter(Document.id == document_id)
        .first()
    )


def update_document(
    db: Session,
    document: Document,
    ocr_result,
    structured_data
):

    document.pdf_type = ocr_result["pdf_type"]
    document.processing_method = ocr_result["method"]
    document.raw_text = ocr_result["text"]
    if isinstance(structured_data, PurchaseReceipt):
        receipt = structured_data
        db.merge(Receipt(document_id=document.id, **receipt.model_dump(),
                         validation_status=receipt.validation_status))
        document.structured_json = {
            "document_type": "purchase_receipt", **receipt.model_dump(mode="json"),
            "validation_status": receipt.validation_status, "review_fields": receipt.review_fields,
        }
    else:
        db.query(Receipt).filter_by(document_id=document.id).delete()
        document.structured_json = structured_data
    document.status = "completed"
    document.error_message = None

    db.commit()


def mark_failed(db: Session, document: Document, message: str):

    document.status = "failed"
    document.error_message = message

    db.commit()


def get_all_documents(db: Session):

    return (
        db.query(Document)
        .order_by(Document.created_at.desc())
        .all()
    )