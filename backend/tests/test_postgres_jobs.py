"""Opt-in PostgreSQL integration tests. All test tables live in a newly created private schema."""
import csv
import json
import re
import multiprocessing
import os
import time
from collections import defaultdict
from datetime import date
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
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
from app.database.models import Batch, BatchDocument, Document, ProcessingJob, Receipt
from app.database.schema import mark_interrupted
from app.services import gemini_service
from app.services import retrieval
from app.database.models import DocumentPage, IndexJob
from sqlalchemy import delete, text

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

    def test_overlapping_batches_share_jobs_and_retry_one_slot(self):
        root = FIXTURES / "reciepts"
        names = [f"receipt_{n:03}_digital.pdf" for n in (1, 2, 3)]
        pdfs = [next(root.rglob(name)).read_bytes() for name in names]
        self.assertEqual(self.client.post("/batches", json={"filenames": names * 34}).status_code, 422)
        for start in (0, 1):
            response = self.client.post("/batches", json={"filenames": names[start:start + 2]})
            self.assertEqual(response.status_code, 201)
            batch_id = response.json()["id"]
            for pos in range(2):
                path = f"/batches/{batch_id}/files/{pos}"
                name, pdf = names[start + pos], pdfs[start + pos]
                if start == pos == 1:
                    self.assertEqual(self.client.post(path, files={"file": (name, b"invalid")}).status_code, 400)
                    progress = self.client.get(f"/batches/{batch_id}").json()
                    self.assertEqual(progress["counts"], {"queued": 1, "upload_failed": 1})
                self.assertEqual(self.client.post(path, files={"file": (name, pdf)}).status_code, 200)
            self.assertEqual(self.client.post(path, files={"file": (name, pdf)}).status_code, 200)
            self.assertEqual(self.client.get(f"/batches/{batch_id}").json()["counts"], {"queued": 2})
        self.assertEqual(len(self.client.get("/batches").json()), 2)
        with self.sessions() as db:
            counts = [db.scalar(select(func.count()).select_from(t)) for t in (Batch, BatchDocument, Document, ProcessingJob)]
            self.assertEqual(counts, [2, 4, 3, 3])
        self.generate.assert_not_called()

    def test_bulk_100(self):
        root = FIXTURES / "reciepts" / "structify_100_test_receipts"
        with (root / "expected_results.csv").open(encoding="utf-8-sig", newline="") as source:
            manifest = list(csv.DictReader(source))
        self.assertEqual(len(manifest), 100)
        # Replace the second eligible receipt with the first. Keep all five missing-currency cases.
        selections = [manifest[0], manifest[0], *manifest[2:]]
        expected = {row["receipt_number"]: row for row in selections}
        self.assertEqual(len(expected), 99)
        response = self.client.post("/batches", json={"filenames": [r["filename"] for r in selections]})
        self.assertEqual(response.status_code, 201)
        batch = f"/batches/{response.json()['id']}"

        def upload(position, invalid=False):
            name = selections[position]["filename"]
            payload = b"not a PDF" if invalid else (root / name).read_bytes()
            result = self.client.post(f"{batch}/files/{position}", files={"file": (name, payload)})
            self.assertEqual(result.status_code, 400 if invalid else 200, name)

        bad_slot = 42
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda pos: upload(pos, pos == bad_slot), range(100)))
        progress = self.client.get(batch).json()
        self.assertEqual(progress["counts"], {"queued": 99, "upload_failed": 1})
        self.assertIsNone(progress["files"][bad_slot]["document_id"])
        upload(bad_slot)
        progress = self.client.get(batch).json()
        self.assertEqual(progress["counts"], {"queued": 100})
        ids = [item["document_id"] for item in progress["files"]]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(set(ids)), 99)

        ctx = multiprocessing.get_context("spawn")
        ready = ctx.Event()
        worker = ctx.Process(target=interruptible_worker, args=(self.schema, ready))
        worker.start()
        try:
            self.assertTrue(ready.wait(60), "Worker did not reach the model boundary")
            with self.sessions() as db:
                interrupted_id = db.scalars(select(ProcessingJob.document_id)
                                            .where(ProcessingJob.status == "processing")).one()
        finally:
            worker.terminate()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertNotEqual(worker.exitcode, 0)

        # Resume in the surviving process. The killed worker's lease expires naturally.
        self.generate.side_effect = ClientError(429, {"error": {"code": 429, "details": [{"retryDelay": "120s"}]}})
        self.assertTrue(jobs.run_one(self.sessions))
        with self.sessions.begin() as db:
            waiting = db.scalars(select(ProcessingJob).where(ProcessingJob.status == "waiting_for_quota")).one()
            quota_id = waiting.document_id
            self.assertEqual(waiting.failures, 0)
            self.assertGreater((waiting.available_at - db.scalar(select(func.now()))).total_seconds(), 110)
            # Advance only this job's due time after verifying the persisted backoff.
            waiting.available_at = func.now()

        def mock_receipt(*, contents, **kwargs):
            match = re.search(r"\bTEST-\d{4}\b", contents)
            if not match:
                raise ValueError("OCR text is missing the synthetic receipt number")
            row = expected[match.group()]
            fields = {k: row[k] or None for k in ("merchant", "receipt_date", "currency", "total_amount")}
            return SimpleNamespace(text=json.dumps({"document_type": "purchase_receipt", **fields}))

        self.generate.side_effect = mock_receipt
        for _ in range(99):
            self.assertTrue(jobs.run_one(self.sessions), "Queue stopped before all receipts were processed")
        self.assertEqual(self.generate.call_count, 100)  # one quota response and 99 successful responses

        def assert_final_state():
            progress = self.client.get(batch).json()
            self.assertEqual(progress["counts"], {"completed": 100})
            self.assertEqual(len(progress["files"]), 100)
            for pos, (item, row) in enumerate(zip(progress["files"], selections)):
                self.assertEqual((item["position"], item["document_id"], item["filename"], item["validation_status"]),
                                 (pos, ids[pos], row["filename"], row["analytics_status"]))
            with self.sessions() as db:
                tables = (BatchDocument, Document, ProcessingJob, Receipt)
                self.assertEqual([db.scalar(select(func.count()).select_from(t)) for t in tables], [100, 99, 99, 99])
                for doc_id, attempts in db.execute(select(ProcessingJob.document_id, ProcessingJob.attempts)):
                    self.assertEqual(attempts, 1 + (doc_id == interrupted_id) + (doc_id == quota_id))

        assert_final_state()
        replay = self.client.post(f"/jobs/{interrupted_id}/retry")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), {"task_id": interrupted_id, "status": "completed"})
        self.assertFalse(jobs.run_one(self.sessions))
        assert_final_state()

    def test_analytics_csv_spending(self):
        root = FIXTURES / "reciepts" / "structify_100_test_receipts"
        with (root / "expected_results.csv").open(encoding="utf-8-sig", newline="") as source:
            manifest = list(csv.DictReader(source))
        unique = [manifest[0], *manifest[2:]]
        selections = [unique[0], *unique]
        with self.sessions.begin() as db:
            docs = {r["filename"]: Document(filename=r["filename"], pdf_type=r["type"],
                    processing_method="fixture", status="completed", raw_text="", structured_json={})
                    for r in unique}
            batch = Batch()
            db.add_all([batch, *docs.values()])
            db.flush()
            for r in unique:
                db.add(Receipt(document_id=docs[r["filename"]].id, merchant=r["merchant"],
                               receipt_date=date.fromisoformat(r["receipt_date"]), currency=r["currency"] or None,
                               total_amount=Decimal(r["total_amount"]), validation_status=r["analytics_status"]))
            for i, r in enumerate(selections):
                db.add(BatchDocument(batch_id=batch.id, position=i, filename=r["filename"],
                                     document_id=docs[r["filename"]].id))

        def get(endpoint, **filters):
            response = self.client.get("/analytics/" + endpoint, params=filters)
            self.assertEqual(response.status_code, 200)
            return response.json()

        summary = get("spending")
        self.assertEqual(summary["counts"], {"total": 99, "eligible": 94, "needs_review": 5})
        totals, merchants = defaultdict(Decimal), defaultdict(Decimal)
        for r in unique:
            if r["analytics_status"] == "eligible":
                totals[r["currency"]] += Decimal(r["total_amount"])
                merchants[r["currency"], r["merchant"]] += Decimal(r["total_amount"])
        self.assertEqual({r["currency"]: Decimal(r["amount"]) for r in summary["totals"]}, totals)
        self.assertEqual([(r["currency"], r["month"], Decimal(r["amount"])) for r in summary["monthly"]],
                         [(code, "2026-11", totals[code]) for code in sorted(totals)])
        for code in totals:
            expected = sorted([(m, a) for (c, m), a in merchants.items() if c == code], key=lambda x: (-x[1], x[0]))[:5]
            self.assertEqual([(r["merchant"], Decimal(r["amount"])) for r in summary["merchants"]
                              if r["currency"] == code], expected)

        criteria = dict(start="2026-11-01", end="2026-11-01", currency="INR", merchant="Paper Street")
        contributing = [r for r in unique if r["receipt_date"] == criteria["start"] and
                        r["merchant"] == criteria["merchant"] and r["currency"] == criteria["currency"]]
        filtered = get("spending", **criteria)
        self.assertEqual(Decimal(filtered["totals"][0]["amount"]), sum(Decimal(r["total_amount"]) for r in contributing))
        rows = get("receipts", **criteria, status="eligible", month="2026-11")["rows"]
        self.assertCountEqual([r["filename"] for r in rows], [r["filename"] for r in contributing])
        review = get("receipts", status="needs_review")["rows"]
        self.assertCountEqual([r["filename"] for r in review], [r["filename"] for r in unique if not r["currency"]])
        self.assertTrue(all(r["document_id"] and r["currency"] is None for r in review))
        self.assertTrue(get("receipts", limit=25)["has_more"])
        self.assertEqual(get("spending", start="2027-01-01")["totals"], [])
        self.assertEqual(get("options")["currencies"], sorted(totals))
        self.assertEqual(self.client.get("/analytics/spending?start=2026-12-01&end=2026-11-01").status_code, 422)
        self.generate.assert_not_called()
        self.generate.return_value.text = '{"intent":"totals"}'
        chat = self.client.post("/chat", json={"question": "What was my total spending?"}).json()
        self.assertEqual(set(chat["answer"].splitlines()), {f"{code} {amount:.6f}" for code, amount in totals.items()})
        self.assertTrue(all(row["validation_status"] == "eligible" for row in chat["sources"]))

    def test_analytics_precision_and_months(self):
        with self.sessions.begin() as db:
            for day, amount in [(date(2026, 11, 30), "9007199254740993.000001"), (date(2026, 12, 1), "0.000002")]:
                doc = Document(filename="precision.pdf", pdf_type="digital", processing_method="fixture",
                               status="completed", raw_text="", structured_json={})
                db.add(doc)
                db.flush()
                db.add(Receipt(document_id=doc.id, receipt_date=day, total_amount=Decimal(amount), merchant="Test",
                               currency="USD", validation_status="eligible"))
        data = self.client.get("/analytics/spending").json()
        self.assertEqual(data["totals"], [{"currency": "USD", "amount": "9007199254740993.000003"}])
        self.assertEqual([(r["month"], r["amount"]) for r in data["monthly"]],
                         [("2026-11", "9007199254740993.000001"), ("2026-12", "0.000002")])
        response = self.client.get("/analytics/receipts?status=eligible&currency=USD&month=2026-12")
        self.assertEqual([r["amount"] for r in response.json()["rows"]], ["0.000002"])

    def prepare_retrieval(self):
        with self.engine.begin() as con:
            retrieval.prepare_vectors(con)

    def test_retrieval_storage_retry_backfill_and_deletion(self):
        self.prepare_retrieval()
        doc_id = self.upload("receipt_001_digital.pdf")["task_id"]
        self.generate.return_value.text = '{"document_type":"purchase_receipt","merchant":"Paper Street","receipt_date":"2026-11-01","currency":"INR","total_amount":"137.13"}'
        jobs.run_one(self.sessions)
        route = f"/retrieval/documents/{doc_id}/index"
        def state():
            return self.client.get(route).json()["status"]
        self.assertEqual(state(), "queued")
        with patch.object(retrieval.Embeddings, "embed", side_effect=TimeoutError):
            retrieval.run_index_job(self.sessions)
        self.assertEqual(state(), "failed")
        with self.sessions() as db:
            self.assertEqual(db.get(Document, doc_id).status, "completed")
            self.assertEqual(db.get(Receipt, doc_id).validation_status, "eligible")
            self.assertIn("Paper Street", db.get(DocumentPage, (doc_id, 1)).text)
        # Recreate a legacy document that has an original PDF but no page rows.
        with self.sessions.begin() as db:
            db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc_id))
        self.client.post(route)
        def embed(inputs, query=False):
            return [[1.0, 0.0] if "astronomy" not in item else [0.0, 1.0] for item in inputs]
        with patch.dict(os.environ, EMBEDDING_DIMENSIONS="2"), patch.object(retrieval.Embeddings, "embed", side_effect=embed) as mocked:
            retrieval.run_index_job(self.sessions)
            self.assertEqual(state(), "completed")
            self.assertEqual(mocked.call_count, 1)
            self.client.post(route)
            retrieval.run_index_job(self.sessions)
            self.assertEqual(mocked.call_count, 1)
            def search(query, ids):
                response = self.client.post("/retrieval/search", json={"query": query, "document_ids": ids, "top_k": 1})
                self.assertEqual(response.status_code, 200)
                return response.json()["results"]
            hit, = search("paper", [doc_id])
            self.assertEqual((hit["document_id"], hit["page_number"], hit["score"]), (doc_id, 1, 1))
            self.assertEqual(search("astronomy", [doc_id]), [])
            self.assertEqual(search("paper", []), [])
            # Simulate a partially migrated corpus with vectors from an older model.
            with self.sessions.begin() as db:
                db.execute(text("""INSERT INTO document_chunks
                    (document_id,page_number,ordinal,content,space,embedding)
                    VALUES (:id,1,1,'Old model chunk','previous-model','[1,0,0]')"""), {"id": doc_id})
            self.assertEqual(search("paper", None), [hit])
            with self.sessions.begin() as db:
                db.get(DocumentPage, (doc_id, 1)).text = "Revised warranty terms."
            self.client.post(route)
            retrieval.run_index_job(self.sessions)
            changed, = search("warranty", [doc_id])
            self.assertEqual(changed["text"], "Revised warranty terms.")
            with self.sessions.begin() as db:
                self.assertEqual(db.scalar(text("SELECT count(*) FROM document_chunks")), 1)
                db.delete(db.get(Document, doc_id))
            with self.sessions() as db:
                self.assertIsNone(db.get(IndexJob, doc_id))
                self.assertIsNone(db.get(DocumentPage, (doc_id, 1)))
                self.assertEqual(db.scalar(text("SELECT count(*) FROM document_chunks")), 0)
            self.assertEqual(search("paper", None), [])
        self.assertEqual(self.generate.call_count, 1)

    @skipUnless(os.getenv("STRUCTIFY_LIVE_OLLAMA") == "1", "opt-in live Ollama evaluation")
    def test_retrieval_live_ollama(self):
        from test_retrieval import policy_pdf

        self.prepare_retrieval()
        fixtures = {
            "catalog.pdf": policy_pdf(
                "Product description: The Alpine commuter backpack has a waterproof nylon shell, padded laptop pocket and reflective straps.",
                "Limited warranty: Manufacturing defects in the backpack zipper are covered for two years. Present proof of purchase for a free repair."),
            "returns.pdf": policy_pdf(
                "Return policy: Unused goods may be returned for a full refund within 30 days. Bring your receipt and the original packaging."),
        }
        ids = {}
        for name, content in fixtures.items():
            ids[name] = self.client.post("/upload", files={"file": (name, content)}).json()["task_id"]
        ids["receipt"] = self.upload("receipt_001_digital.pdf")["task_id"]
        self.generate.return_value.text = '{"kind":"synthetic test document"}'
        for _ in ids:
            self.assertTrue(jobs.run_one(self.sessions))
            self.assertTrue(retrieval.run_index_job(self.sessions))
        with self.sessions() as db:
            dimensions = db.execute(text("SELECT DISTINCT public.vector_dims(embedding) FROM document_chunks")).scalars().all()
            self.assertEqual(dimensions, [768])
        for question, name, page in [
            ("How long is a broken zipper covered for repair?", "catalog.pdf", 2),
            ("Can I get my money back for unused goods?", "returns.pdf", 1),
            ("What material and pockets does the commuter bag have?", "catalog.pdf", 1),
        ]:
            hits = self.client.post("/retrieval/search", json={"query": question, "top_k": 1}).json()["results"]
            self.assertTrue(hits, question)
            print(f"Live retrieval: {name} page {page}, score {hits[0]['score']:.3f}", flush=True)
            self.assertEqual((hits[0]["document_id"], hits[0]["page_number"]), (ids[name], page))
            quote = hits[0]["text"]
            self.generate.side_effect = [SimpleNamespace(text='{"intent":"document"}'),
                                         SimpleNamespace(text=json.dumps({"passages": [{"source": 1, "quote": quote}]}))]
            reply = self.client.post("/chat", json={"question": question}).json()
            citation, = reply["sources"]
            self.assertEqual((citation["document_id"], citation["page_number"]), (ids[name], page))
            source = self.client.get(f"/documents/{ids[name]}/pages/{page}").json()
            self.assertIn(citation["text"], source["text"])
        unrelated = self.client.post("/retrieval/search", json={"query": "How do neutron stars form after a supernova?"})
        self.assertEqual(unrelated.json()["results"], [])

    def test_retrieval_legacy_page_markers(self):
        self.prepare_retrieval()
        with self.sessions.begin() as db:
            doc = Document(filename="archived.pdf", status="completed", pdf_type="scanned", processing_method="tesseract",
                           structured_json={}, raw_text="\n----- PAGE 2 -----\nWarranty policy\n----- PAGE 4 -----\nReturn policy")
            db.add(doc)
            db.flush()
            doc_id = doc.id
        route = f"/retrieval/documents/{doc_id}/index"
        self.assertEqual(self.client.post(route).status_code, 202)
        with patch.dict(os.environ, EMBEDDING_DIMENSIONS="2"), patch.object(
                retrieval.Embeddings, "embed", return_value=[[1, 0], [0, 1]]):
            self.assertTrue(retrieval.run_index_job(self.sessions))
        with self.sessions() as db:
            self.assertEqual([(p.page_number, p.text) for p in db.scalars(
                select(DocumentPage).where(DocumentPage.document_id == doc_id).order_by(DocumentPage.page_number))],
                [(2, "Warranty policy"), (4, "Return policy")])
        self.assertEqual(self.client.get(route).json()["status"], "completed")
        self.generate.assert_not_called()
