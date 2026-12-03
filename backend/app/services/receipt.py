from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator


# Currencies supported by the first spending reports. Other codes require review.
SUPPORTED_CURRENCIES = {"INR", "USD", "EUR", "GBP", "IDR", "JPY", "CAD", "AUD", "SGD", "MYR"}


class PurchaseReceipt(BaseModel):
    merchant: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    receipt_date: date | None = None
    currency: str | None = None
    total_amount: Annotated[Decimal, Field(max_digits=24, decimal_places=6, ge=0, allow_inf_nan=False)] | None = None

    @field_validator("receipt_date", mode="before")
    @classmethod
    def parse_printed_date(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Expected an ISO date")
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Expected YYYY-MM-DD")
        return parsed

    @field_validator("currency")
    @classmethod
    def supported_currency(cls, value):
        if value is None:
            return None
        code = value.strip().upper()
        if code not in SUPPORTED_CURRENCIES:
            raise ValueError("Unrecognized or unsupported currency")
        return code

    @classmethod
    def from_extraction(cls, fields):
        # Keep usable fields even when another field fails validation.
        try:
            return cls.model_validate(fields)
        except ValidationError as exc:
            cleaned = dict(fields)
            for error in exc.errors():
                cleaned[error["loc"][0]] = None
            return cls.model_validate(cleaned)

    @property
    def review_fields(self):
        return [name for name in type(self).model_fields if getattr(self, name) is None]

    @property
    def validation_status(self):
        return "needs_review" if self.review_fields else "eligible"
