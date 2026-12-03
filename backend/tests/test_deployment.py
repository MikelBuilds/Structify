import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

# Never connect to developer services or use their credentials.
os.environ.update(CORS_ORIGINS="http://localhost:5173", DATABASE_URL="postgresql://test:test@localhost/test", GEMINI_API_KEY="test")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable

import main
from app.config import Settings
from app.crud.document_crud import create_document, get_document, get_all_documents, update_document, mark_failed
from app.database.connection import Base, database_url
from app.database.models import Document
from app.database.schema import mark_interrupted
from app.services import gemini_service, ocr_service, extraction_service


def document(**overrides):
    values = dict(id=1, filename="invoice.pdf", status="processing",
                  structured_json={}, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
                  error_message=None)
    values.update(overrides)
    return SimpleNamespace(**values)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.db = MagicMock()
        main.app.dependency_overrides[main.get_db] = lambda: self.db
        self.addCleanup(main.app.dependency_overrides.clear)
        # No lifespan here: schema startup is tested independently, without a live DB.
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.created = self.stack.enter_context(patch.object(main, "enqueue", return_value=document(status="queued")))
        self.get = self.stack.enter_context(patch.object(main, "get_document", return_value=document()))

    def test_health_database_failure(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.db.execute.side_effect = RuntimeError("offline")
        self.assertEqual(self.client.get("/health").status_code, 503)

    def test_invalid_uploads(self):
        for name, body, status in [("a.txt", b"hi", 400), ("a.pdf", b"bad", 400),
                                    ("a.pdf", b"", 400), ("a.pdf", b"%PDF-" + b"x" * (20*1024*1024), 413)]:
            with self.subTest(name=name, size=len(body)):
                self.assertEqual(self.client.post("/upload", files={"file": (name, body)}).status_code, status)
        self.created.assert_not_called()

    def test_upload_passes_validated_bytes_and_safe_filename_to_queue(self):
        response = self.client.post("/upload", files={"file": ("../../same.pdf", b"%PDF-test")})
        self.assertEqual(response.json()["status"], "queued")
        self.created.assert_called_once_with(self.db, "same.pdf", b"%PDF-test")

    def test_results_and_history_contract(self):
        response = self.client.get("/results/1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["structured_data"], {})
        self.assertIn("error_message", response.json())
        with patch.object(main, "get_all_documents", return_value=[document()]):
            self.assertEqual(self.client.get("/documents").json()[0]["filename"], "invoice.pdf")
        self.get.return_value = None
        self.assertEqual(self.client.get("/results/123").status_code, 404)

    def test_original_pdf_endpoint_is_disabled(self):
        result = self.client.get("/pdf/1")
        self.assertEqual(result.status_code, 410)
        self.assertIn("private", result.json()["detail"])
        self.get.assert_not_called()

    def test_cors_explicit_origin(self):
        good = self.client.options("/upload", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        self.assertEqual(good.headers["access-control-allow-origin"], "http://localhost:5173")
        bad = self.client.options("/upload", headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", bad.headers)


class ProcessingTests(unittest.TestCase):
    def test_gemini_sdk_parsing_and_rejections(self):
        with patch.object(gemini_service.genai, "Client") as factory:
            client = factory.return_value.__enter__.return_value
            for body, expected in [('```json\n{"total": 12}\n```', {"total": 12}), ('{"x": null}', {"x": None})]:
                client.models.generate_content.return_value.text = body
                self.assertEqual(gemini_service.extract_invoice_data("invoice"), expected)
            for body in ("", None, "not json"):
                client.models.generate_content.return_value.text = body
                with self.assertRaises(ValueError):
                    gemini_service.extract_invoice_data("invoice")
            self.assertEqual(factory.call_args.kwargs["http_options"].timeout, 120000)

    def test_ocr_renders_one_page_and_cleans_on_failure(self):
        for fail in (False, True):
            with patch.object(ocr_service, "pdfinfo_from_path", return_value={"Pages": 2}), patch.object(ocr_service, "convert_from_path") as render, patch.object(ocr_service.Image, "open"), patch.object(ocr_service.pytesseract, "image_to_string", return_value="hello") as ocr:
                folders = []
                def convert(*args, **kwargs):
                    self.assertEqual(kwargs["first_page"], kwargs["last_page"])
                    folders.append(Path(kwargs["output_folder"]))
                    return [str(folders[-1] / "page.ppm")]
                render.side_effect = convert
                if fail:
                    ocr.side_effect = RuntimeError("OCR timeout")
                    with self.assertRaises(RuntimeError):
                        list(ocr_service.scanned_pages("test.pdf"))
                else:
                    self.assertEqual(list(ocr_service.scanned_pages("test.pdf")), [(1, "hello"), (2, "hello")])
                self.assertTrue(all(not folder.exists() for folder in folders))

    def test_empty_document_is_rejected(self):
        with patch.object(extraction_service.pdfplumber, "open") as opened:
            opened.return_value.__enter__.return_value.pages = []
            with self.assertRaisesRegex(ValueError, "No text"):
                extraction_service.extract_text("empty.pdf")


class ConfigurationTests(unittest.TestCase):
    def test_settings_and_database_url_validation(self):
        settings = Settings()
        settings.validate()
        self.assertFalse(any(name.startswith("R2_") for name in vars(Settings)))
        for value in ("", "mongodb://host/database", "postgresql:///missing-host", "password"):
            with self.assertRaisesRegex(RuntimeError, "DATABASE_URL"):
                database_url(value)
        url = database_url("postgresql://u:p@ep-test.neon.tech/db?sslmode=disable")
        self.assertEqual(url.drivername, "postgresql+psycopg")
        self.assertEqual(url.query["sslmode"], "require")
        self.assertEqual(database_url("postgresql://u:p@host/db?sslmode=verify-full").query["sslmode"], "verify-full")


@compiles(JSONB, "sqlite")
def sqlite_jsonb(type_, compiler, **kwargs):
    return "JSON"


class DatabaseTests(unittest.TestCase):
    def test_crud_and_interrupted_jobs(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            first = create_document(db, "a.pdf")
            second = create_document(db, "a.pdf")
            self.assertNotEqual(first.id, second.id)
            update_document(db, first, {"pdf_type": "digital", "method": "pdfplumber", "text": "text"}, {"total": 42})
            mark_interrupted(db)
            db.expire_all()
            self.assertEqual(get_document(db, first.id).structured_json, {"total": 42})
            self.assertEqual(second.status, "failed")
            self.assertIn("interrupted", second.error_message)
            mark_failed(db, first, "OCR failed")
            self.assertEqual(first.error_message, "OCR failed")
            self.assertEqual(len(get_all_documents(db)), 2)
        engine.dispose()

    def test_postgres_schema_preserves_columns(self):
        ddl = str(CreateTable(Document.__table__).compile(dialect=postgresql.dialect()))
        self.assertIn("JSONB", ddl)
        self.assertNotIn("storage_key", ddl)
        self.assertIn("TIMESTAMP WITH TIME ZONE", ddl)
        for name in ("error_message", "updated_at", "raw_text", "processing_method"):
            self.assertIn(name, ddl)

    def test_api_can_run_without_embedded_worker(self):
        async def start():
            async with main.lifespan(main.app):
                pass
        with patch.object(main.settings, "EMBEDDED_WORKER", False), patch.object(main, "Thread") as thread, patch.object(main, "initialize_database"), patch.object(main, "mark_interrupted"), patch.object(main, "SessionLocal"):
            asyncio.run(start())
            thread.return_value.start.assert_not_called()

    def test_startup_checks_schema_and_marks_interrupted(self):
        async def start():
            async with main.lifespan(main.app):
                pass
        with patch.object(main, "worker_loop"), patch.object(main, "initialize_database") as init, patch.object(main, "SessionLocal"), patch.object(main, "mark_interrupted") as interrupted, patch.object(main.engine, "dispose"):
            asyncio.run(start())
            init.assert_called_once()
            interrupted.assert_called_once()
            init.side_effect = RuntimeError("private DSN")
            with self.assertRaisesRegex(RuntimeError, "Unable to initialize PostgreSQL") as error:
                asyncio.run(start())
            self.assertNotIn("private DSN", str(error.exception))


if __name__ == "__main__":
    unittest.main()
