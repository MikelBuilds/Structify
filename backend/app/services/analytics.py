"""Read-only spending queries over the one-receipt-per-document table."""
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Text, cast, func, select

from app.database.models import Document, Receipt


@dataclass(frozen=True)
class SpendingFilters:
    start: date | None = None
    end: date | None = None
    currency: str | None = None
    merchant: str | None = None

    def conditions(self):
        result = []
        if self.start:
            result.append(Receipt.receipt_date >= self.start)
        if self.end:
            result.append(Receipt.receipt_date <= self.end)
        if self.currency:
            result.append(Receipt.currency == self.currency)
        if self.merchant:
            result.append(Receipt.merchant == self.merchant)
        return result


def spending_summary(db, filters):
    conditions = filters.conditions()
    eligible = Receipt.validation_status == "eligible"
    count = func.count()
    counts = db.execute(select(
        count.label("total"), count.filter(eligible).label("eligible"),
        count.filter(Receipt.validation_status == "needs_review").label("needs_review")
    ).select_from(Receipt).where(*conditions)).mappings().one()

    amount = func.sum(Receipt.total_amount)
    currency = Receipt.currency
    def grouped(*dimensions):
        # Cast only after summing NUMERIC. JSON numbers would lose precision in a browser.
        return (select(currency, *dimensions, cast(amount, Text).label("amount"))
                .where(*conditions, eligible)
                .group_by(currency, *dimensions))

    month = func.to_char(Receipt.receipt_date, "YYYY-MM").label("month")
    totals = db.execute(grouped().order_by(currency)).mappings().all()
    monthly = db.execute(grouped(month).order_by(currency, month)).mappings().all()
    ranked = grouped(Receipt.merchant).add_columns(func.row_number().over(
        partition_by=currency, order_by=(amount.desc(), Receipt.merchant)
    ).label("rank")).subquery()
    merchants = db.execute(select(ranked.c.currency, ranked.c.merchant, ranked.c.amount)
                           .where(ranked.c.rank <= 5).order_by(ranked.c.currency, ranked.c.rank)).mappings().all()
    return {"counts": counts, "totals": totals, "monthly": monthly, "merchants": merchants}


def contributing_receipts(db, filters, status, month, offset, limit):
    conditions = filters.conditions()
    if status:
        conditions.append(Receipt.validation_status == status)
    if month:
        conditions.append(func.to_char(Receipt.receipt_date, "YYYY-MM") == month)
    rows = db.execute(select(
        Receipt.document_id, Document.filename, Receipt.merchant, Receipt.receipt_date,
        Receipt.currency, cast(Receipt.total_amount, Text).label("amount"), Receipt.validation_status
    ).join(Document, Document.id == Receipt.document_id).where(*conditions)
      .order_by(Receipt.receipt_date.desc().nulls_last(), Receipt.document_id)
      .offset(offset).limit(limit + 1)).mappings().all()
    return {"rows": rows[:limit], "has_more": len(rows) > limit}


def filter_options(db):
    def values(column):
        return db.scalars(select(column).where(column.is_not(None)).distinct().order_by(column)).all()
    return {"currencies": values(Receipt.currency), "merchants": values(Receipt.merchant)}
