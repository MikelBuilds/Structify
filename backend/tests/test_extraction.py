from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pypdfium2 import PdfDocument

from app.services.extraction_service import extract_text

FIXTURES = Path(__file__).resolve().parents[1] / "test_files"
NATIVE = "College: DBIT"
SCAN = "ABC Technologies"


class ExtractionTests(unittest.TestCase):
    def test_mixed_page_orders(self):
        for files, phrases in [
            (["digital", "scanned"], [NATIVE, SCAN]),
            (["scanned", "digital"], [SCAN, NATIVE]),
        ]:
            with self.subTest(files=files), TemporaryDirectory() as directory:
                path = Path(directory) / "mixed.pdf"
                with PdfDocument.new() as combined:
                    for name in files:
                        with PdfDocument(FIXTURES / f"{name}.pdf") as source:
                            combined.import_pages(source)
                    combined.save(path)
                result = extract_text(str(path))
                for phrase in phrases:
                    self.assertIn(phrase, result["text"])
                self.assertLess(result["text"].index(phrases[0]), result["text"].index(phrases[1]))
                self.assertEqual([p["page_number"] for p in result["pages"]], [1, 2])
                for page, phrase in zip(result["pages"], phrases):
                    self.assertIn(phrase, page["text"])

    def test_hybrid(self):
        result = extract_text(str(FIXTURES / "both.pdf"))
        for phrase in (NATIVE, SCAN):
            self.assertEqual(result["text"].count(phrase), 1, phrase)
        self.assertLess(result["text"].index(NATIVE), result["text"].index(SCAN))
        self.assertEqual(result["pages"], [{"page_number": 1, "text": result["text"]}])

    def test_digital(self):
        with patch("app.services.ocr_service.convert_from_path") as render:
            result = extract_text(str(FIXTURES / "digital.pdf"))
            render.assert_not_called()
        self.assertIn(NATIVE, result["text"])
        self.assertEqual(result["pdf_type"], "digital")

    def test_scanned(self):
        result = extract_text(str(FIXTURES / "scanned.pdf"))
        self.assertIn(SCAN, result["text"])
        self.assertEqual(result["pdf_type"], "scanned")
