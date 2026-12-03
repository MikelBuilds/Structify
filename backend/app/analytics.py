from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.services.analytics import SpendingFilters, contributing_receipts, filter_options, spending_summary

router = APIRouter(prefix="/analytics")


def filters(start: date | None = None, end: date | None = None,
            currency: str | None = None, merchant: str | None = None):
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date.")
    return SpendingFilters(start, end, currency, merchant)


@router.get("/spending")
def summary(criteria: SpendingFilters = Depends(filters), db: Session = Depends(get_db)):
    # Use one snapshot even if a worker commits a receipt between the GROUP BY queries.
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    return spending_summary(db, criteria)


@router.get("/receipts")
def receipts(criteria: SpendingFilters = Depends(filters),
             status: Literal["eligible", "needs_review"] | None = None,
             month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
             offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
             db: Session = Depends(get_db)):
    return contributing_receipts(db, criteria, status, month, offset, limit)


@router.get("/options")
def options(db: Session = Depends(get_db)):
    return filter_options(db)
