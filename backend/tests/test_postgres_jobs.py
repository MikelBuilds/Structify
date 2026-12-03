"""Opt-in PostgreSQL integration tests. All test tables live in a newly created private schema."""
import json
import multiprocessing
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from google.genai.errors import ClientError
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.orm import sessionmaker

import main
from app import jobs
from app.config import settings
from app.database.connection import Base, database_url
from app.database.models import Document, ProcessingJob, Receipt
from app.database.schema import mark_interrupted
from app.services import gemini_service

FIXTURES = Path(__file__).resolve().parents[1] / "test_files"


def isolated_engine(schema):
    url = database_url(os.getenv("STRUCTIFY_TEST_DATABASE_URL") or settings.DATABASE_URL)
    engine = create_engine(url, connect_args={"connect_timeout": 8})
    @event.listens_for(engine, "begin")
    def select_schema(connection):
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
    return engine


def interruptible_worker(schema, reached_model):
    engine = isolated_engine(schema)
    sessions = sessionmaker(engine, expire_on_commit=False)
    def pause(_text):
        reached_model.set()
        Event().wait(90)
        raise AssertionError("Test did not terminate worker")
    with patch.object(jobs, "extract_invoice_data", side_effect=pause):
        jobs.run_one(sessions, lease_seconds=3)


@skipUnless(os.getenv("STRUCTIFY_QUEUE_TEST_POSTGRES") == "1", "opt-in PostgreSQL integration")
class PostgreSQLJobs(TestCase):
    def setUp(self):
        self.schema = "structify_test_" + uuid4().hex
        self.engine = isolated_engine(self.schema)
        self.addCleanup(self.engine.dispose)
        with self.engine.begin() as con:
            con.exec_driver_sql(f'CREATE SCHEMA "{self.schema}"')
            Base.metadata.create_all(con, checkfirst=False)
        self.addCleanup(self.drop_schema)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        def get_db():
            with self.sessions() as db:
                yield db
        self.override = patch.dict(main.app.dependency_overrides, {main.get_db: get_db})
        self.override.start()
        self.addCleanup(self.override.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        model = patch.object(gemini_service.genai, "Client")
        self.generate = model.start().return_value.__enter__.return_value.models.generate_content
        self.addCleanup(model.stop)

    def drop_schema(self):
        with self.engine.begin() as con:
            con.exec_driver_sql(f'DROP SCHEMA "{self.schema}" CASCADE')

    def upload(self, filename):
        root = FIXTURES / "receipts"
        if not root.exists():
            root = FIXTURES / "reciepts"
        path = next(root.rglob(filename))
        response = self.client.post("/upload", files={"file": (filename, path.read_bytes())})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def retry_now(self):
        with self.sessions.begin() as db:
            db.execute(update(ProcessingJob).values(available_at=func.now()))

    def test_killed_worker_concurrent_upload_replay_and_recovery(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            uploads = list(pool.map(self.upload, ["receipt_001_digital.pdf"] * 2))
        doc_id = uploads[0]["task_id"]
        self.assertEqual(uploads[0], uploads[1])
        self.assertEqual(uploads[0]["status"], "queued")
        ctx = multiprocessing.get_context("spawn")
        ready = ctx.Event()
        worker = ctx.Process(target=interruptible_worker, args=(self.schema, ready))
        worker.start()
        try:
            self.assertTrue(ready.wait(45), "Worker did not reach mocked model")
            with self.sessions() as db:
                mark_interrupted(db)
                self.assertEqual(db.get(Document, doc_id).status, "processing")
            self.assertFalse(jobs.run_one(self.sessions))
        finally:
            worker.terminate()
            worker.join(10)

        self.generate.return_value.text = json.dumps({
            "document_type": "purchase_receipt", "merchant": "Paper Street", "currency": "INR",
            "receipt_date": "2026-11-01", "total_amount": "137.13",
        })
        deadline = time.monotonic() + 20
        while not jobs.run_one(self.sessions):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.5)
        self.assertIn("Paper Street", self.generate.call_args.kwargs["contents"])
        self.assertEqual(self.client.post(f"/jobs/{doc_id}/retry").json()["status"], "completed")
        self.assertFalse(jobs.run_one(self.sessions))
        with self.sessions() as db:
            for table in (Document, ProcessingJob, Receipt):
                self.assertEqual(db.scalar(select(func.count()).select_from(table)), 1)
            job = db.get(ProcessingJob, doc_id)
            self.assertTrue(job.original_pdf.startswith(b"%PDF-"))
            self.assertEqual((job.status, job.attempts), ("completed", 2))
            self.assertEqual(db.get(Receipt, doc_id).validation_status, "eligible")

    def test_quota_then_review(self):
        doc_id = self.upload("receipt_100_hybrid.pdf")["task_id"]
        self.generate.side_effect = ClientError(429, {"error": {"code": 429, "details": [
            {"retryDelay": "120s"}]}})
        jobs.run_one(self.sessions)
        with self.sessions() as db:
            job = db.get(ProcessingJob, doc_id)
            self.assertEqual(job.status, "waiting_for_quota")
            self.assertGreater((job.available_at - db.scalar(select(func.now()))).total_seconds(), 110)
            self.assertEqual(job.failures, 0)
        self.assertFalse(jobs.run_one(self.sessions))
        self.retry_now()
        self.generate.side_effect = None
        self.generate.return_value.text = '{"document_type":"purchase_receipt","merchant":"River Cafe","receipt_date":"2026-11-10","total_amount":"1200.00","currency":null}'
        jobs.run_one(self.sessions)
        result = self.client.get(f"/results/{doc_id}").json()
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["structured_data"]["validation_status"], "needs_review")

    def test_failure_manual_retry_then_generic_completion(self):
        doc_id = self.upload("receipt_002_digital.pdf")["task_id"]
        self.generate.return_value.text = "invalid JSON"
        for _ in range(3):
            jobs.run_one(self.sessions)
            self.retry_now()
        self.assertEqual(self.client.get(f"/results/{doc_id}").json()["status"], "failed")
        for _ in range(2):
            self.assertEqual(self.client.post(f"/jobs/{doc_id}/retry").json()["status"], "queued")
        self.generate.return_value.text = '{"invoice_number":"generic-test"}'
        jobs.run_one(self.sessions)
        with self.sessions() as db:
            self.assertEqual(db.get(Document, doc_id).structured_json, {"invoice_number": "generic-test"})
            self.assertIsNone(db.get(Receipt, doc_id))

    def test_rejected_result_rolls_back_and_schedules_retry(self):
        doc_id = self.upload("receipt_001_digital.pdf")["task_id"]
        self.generate.return_value.text = json.dumps({"memo": "invalid PostgreSQL character: " + chr(0)})
        jobs.run_one(self.sessions)
        with self.sessions() as db:
            job = db.get(ProcessingJob, doc_id)
            doc = db.get(Document, doc_id)
            self.assertEqual((job.status, job.failures, doc.status), ("queued", 1, "queued"))
            self.assertIn("Saving results", doc.error_message)
            self.assertEqual(doc.structured_json, {})
