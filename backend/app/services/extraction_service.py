import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException

from app.services.ocr_service import scanned_pages
from app.services.pdf_service import extract_page


def extract_text(pdf_path: str) -> dict:
    extracted = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text, kind = extract_page(pdf_path, page)
                extracted.append((page.page_number, text, kind))
                page.close()
    except PdfminerException:
        # Poppler may still read a PDF whose native structure pdfminer cannot parse.
        extracted = [(n, text, "scanned") for n, text in scanned_pages(pdf_path)]

    kinds = {kind for _, text, kind in extracted if text}
    if not kinds:
        raise ValueError("No text could be extracted from PDF")
    kind = next(iter(kinds)) if len(kinds) == 1 else "mixed"
    methods = {"digital": "pdfplumber", "scanned": "tesseract", "mixed": "pdfplumber+tesseract"}

    # Retain the existing scanned-page marker for consumers of the combined text.
    parts = [
        f"\n----- PAGE {n} -----\n{text}" if source == "scanned" else text
        for n, text, source in extracted if text
    ]
    return {
        "pdf_type": kind, "method": methods[kind], "text": "\n".join(parts),
        "pages": [{"page_number": n, "text": text} for n, text, _ in extracted],
    }
