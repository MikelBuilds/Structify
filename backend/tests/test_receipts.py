import json
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import create_engine, select

from app.crud.document_crud import create_document, update_document
from app.database.models import Base, Receipt
from app.services import gemini_service
from sqlalchemy.orm import Session
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB


@compiles(JSONB, "sqlite")
def sqlite_jsonb(type_, compiler, **kwargs):
    return "JSON"


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        provider = patch.object(gemini_service.genai, "Client")
        self.response = provider.start().return_value.__enter__.return_value.models.generate_content.return_value
        self.addCleanup(provider.stop)
        self.fields = {"document_type": "purchase_receipt", "merchant": " Paper Shop ",
                       "receipt_date": "2026-11-30", "currency": "inr", "total_amount": "149.90"}

    def extract(self, **changes):
        self.response.text = json.dumps(self.fields | changes)
        return gemini_service.extract_invoice_data("synthetic receipt")

    def test_receipt_and_review_round_trip(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            for changes in ({}, {"currency": None}, {"total_amount": "ambiguous"}):
                doc = create_document(db, "receipt.pdf")
                update_document(db, doc, {"text": "receipt", "method": "pdfplumber", "pdf_type": "digital"},
                                self.extract(**changes))
                data = doc.structured_json
                self.assertEqual(data["review_fields"], list(changes))
                for name in changes:
                    self.assertIsNone(data[name])
                self.assertEqual(doc.status, "completed")
                self.assertEqual(data["validation_status"], "needs_review" if changes else "eligible")
                if not changes:
                    self.assertEqual(data["total_amount"], "149.90")
            rows = db.scalars(select(Receipt).where(Receipt.validation_status == "eligible")).all()
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual((row.merchant, row.receipt_date, row.currency, row.total_amount),
                             ("Paper Shop", date(2026, 11, 30), "INR", Decimal("149.90")))

    def test_missing_and_invalid_fields(self):
        for key, value in [("currency", "ZZZ"), ("currency", "$"), ("receipt_date", "2026-02-30"),
                           ("receipt_date", 123456), ("merchant", "  "), ("total_amount", True),
                           ("total_amount", "NaN"), ("total_amount", "-20"), ("total_amount", "2.0000001")]:
            with self.subTest(key=key, value=value):
                receipt = self.extract(**{key: value})
                self.assertEqual(receipt.review_fields, [key])
                self.assertEqual(receipt.validation_status, "needs_review")

    def test_decimal_precision_in_numeric_json(self):
        self.response.text = json.dumps(self.fields).replace('"149.90"', "123456789012345678.123456")
        result = gemini_service.extract_invoice_data("synthetic receipt")
        self.assertEqual(result.total_amount, Decimal("123456789012345678.123456"))
        self.assertEqual(self.extract(total_amount=0).validation_status, "eligible")

    def test_empty_responses_and_generic_document(self):
        for body in ("null", "{}", "[]", "false"):
            self.response.text = body
            with self.assertRaises(ValueError):
                gemini_service.extract_invoice_data("synthetic document")
        self.response.text = '{"invoice_number":"A1","amount_due":12.5}'
        self.assertEqual(gemini_service.extract_invoice_data("unpaid invoice"),
                         {"invoice_number": "A1", "amount_due": 12.5})
