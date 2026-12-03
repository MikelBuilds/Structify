from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from app.chat import Evidence, Plan


class ChatTests(TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_ambiguous_date(self):
        with patch("app.chat.ask_model", return_value=Plan(intent="clarify", prompt="Which November?")):
            result = self.client.post("/chat", json={"question": "How much last November?"}).json()
            self.assertEqual(result["answer"], "Which November?")
            self.assertEqual(result["kind"], "clarify")

    def test_missing_evidence_and_embedding_outage(self):
        with patch("app.chat.ask_model", return_value=Plan(intent="document")) as model:
            with patch("app.chat.search", return_value=[]):
                self.assertEqual(self.client.post("/chat", json={"question": "Warranty?"}).json()["sources"], [])
                self.assertEqual(model.call_count, 1)
            with patch("app.chat.search", side_effect=TimeoutError):
                self.assertEqual(self.client.post("/chat", json={"question": "Warranty?"}).status_code, 503)

    def test_ungrounded_quote_and_unknown_source(self):
        evidence = Evidence(passages=[{"source": 1, "quote": "Free replacement"}, {"source": 2, "quote": "Warranty"}])
        with patch("app.chat.ask_model", side_effect=[Plan(intent="document"), evidence]), patch(
                "app.chat.search", return_value=[{"text": "Original packaging required."}]):
            self.assertEqual(self.client.post("/chat", json={"question": "Warranty?"}).json()["sources"], [])

    def test_invalid_model_response(self):
        with patch("app.chat.genai.Client") as client:
            client.return_value.__enter__.return_value.models.generate_content.return_value.text = '{"intent":"run_sql"}'
            self.assertEqual(self.client.post("/chat", json={"question": "Spending?"}).status_code, 503)
    def test_clarification_reply_uses_original_question_and_applies_filters(self):
        from datetime import date
        plan = Plan(intent="totals", start=date(2026, 11, 1), end=date(2026, 11, 30), currency="USD")
        with patch("app.chat.ask_model", return_value=plan) as model, patch(
                "app.chat.spending_summary", return_value={"totals": []}) as summary, patch(
                "app.chat.contributing_receipts", return_value={"rows": [], "has_more": False}):
            payload = {"previous_question": "November spending in USD?", "clarification": "Which year?", "question": "2026"}
            result = self.client.post("/chat", json=payload).json()
            self.assertEqual(model.call_args.args[1], payload)
            self.assertEqual(summary.call_args.args[1].start, date(2026, 11, 1))
            self.assertEqual(result["filters"]["currency"], "USD")
            self.assertIn("No eligible receipts", result["answer"])
