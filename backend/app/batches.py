from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Batch, BatchDocument, Document, ProcessingJob, Receipt
from app.jobs import enqueue
from app.uploads import read_pdf

router = APIRouter(prefix="/batches")
FileName = Annotated[str, StringConstraints(min_length=1, max_length=255)]


class BatchSelection(BaseModel):
    filenames: list[FileName] = Field(min_length=1, max_length=100)


@router.post("", status_code=201)
def create_batch(selection: BatchSelection, db: Session = Depends(get_db)):
    batch = Batch()
    db.add(batch)
    db.flush()
    for position, filename in enumerate(selection.filenames):
        if chr(0) in filename or "/" in filename or chr(92) in filename:
            raise HTTPException(422, "Each selection must have a plain filename.")
        db.add(BatchDocument(batch_id=batch.id, position=position, filename=filename))
    db.commit()
    return {"id": batch.id}


@router.get("")
def recent_batches(db: Session = Depends(get_db)):
    rows = db.execute(select(Batch.id, Batch.created_at, func.count(BatchDocument.position).label("total"))
                      .join(BatchDocument).group_by(Batch.id).order_by(Batch.id.desc()).limit(100))
    return rows.mappings().all()


@router.get("/{batch_id}")
def batch_progress(batch_id: int, db: Session = Depends(get_db)):
    query = (select(BatchDocument.position, BatchDocument.filename, BatchDocument.document_id,
                    BatchDocument.upload_error, ProcessingJob.status, Document.error_message,
                    Receipt.validation_status)
             .select_from(BatchDocument).outerjoin(ProcessingJob, ProcessingJob.document_id == BatchDocument.document_id)
             .outerjoin(Document, Document.id == BatchDocument.document_id)
             .outerjoin(Receipt, Receipt.document_id == BatchDocument.document_id)
             .where(BatchDocument.batch_id == batch_id).order_by(BatchDocument.position))
    files = [dict(row) for row in db.execute(query).mappings()]
    if not files:
        raise HTTPException(404, "Batch not found.")
    for item in files:
        if item["status"] is None:
            item["status"] = "upload_failed" if item["upload_error"] else "awaiting_upload"
    return {"id": batch_id, "files": files, "counts": Counter(item["status"] for item in files)}


@router.post("/{batch_id}/files/{position}")
def upload_batch_file(batch_id: int, position: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    slot = db.get(BatchDocument, (batch_id, position), with_for_update=True)
    if slot is None:
        raise HTTPException(404, "Batch selection not found.")
    try:
        filename, content = read_pdf(file)
        if filename != slot.filename and not slot.upload_error:
            raise HTTPException(409, "Choose the file named in this row.")
    except HTTPException as exc:
        if slot.document_id is None:
            slot.upload_error = exc.detail
            db.commit()
        raise
    document = enqueue(db, filename, content)
    if slot.document_id is not None and slot.document_id != document.id:
        raise HTTPException(409, "This selection already has an accepted PDF.")
    slot.filename = filename
    slot.document_id = document.id
    slot.upload_error = None
    db.commit()
    return {"task_id": document.id, "status": document.status}
