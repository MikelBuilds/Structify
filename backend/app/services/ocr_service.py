from contextlib import contextmanager
from tempfile import TemporaryDirectory

import pytesseract
from pdf2image import convert_from_path, pdfinfo_from_path
from PIL import Image, ImageDraw

from app.config import settings

if settings.TESSERACT_PATH:
    pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_PATH


@contextmanager
def render_page(pdf_path, number):
    """Keep only one Poppler rendering on disk and in memory at a time."""
    with TemporaryDirectory(prefix="structify-page-") as directory:
        paths = convert_from_path(
            pdf_path, poppler_path=settings.POPPLER_PATH, first_page=number,
            last_page=number, output_folder=directory, paths_only=True,
            thread_count=1, timeout=60, size=2500,
        )
        if not paths:
            raise ValueError("Unable to render PDF page")
        with Image.open(paths[0]) as image:
            yield image


def ocr_page(pdf_path, number):
    with render_page(pdf_path, number) as image:
        return pytesseract.image_to_string(image, timeout=60).strip()


def image_words(pdf_path, page, native_words):
    """OCR only image rectangles. Return words in pdfplumber's page coordinates."""
    with render_page(pdf_path, page.page_number) as image:
        sx, sy = image.width / page.width, image.height / page.height
        left, top = page.bbox[:2]

        def pixel_box(obj):
            return (
                max(0, round((obj["x0"] - left) * sx)),
                max(0, round((obj["top"] - top) * sy)),
                min(image.width, round((obj["x1"] - left) * sx)),
                min(image.height, round((obj["bottom"] - top) * sy)),
            )

        draw = ImageDraw.Draw(image)
        for word in native_words:
            x, y, right, bottom = pixel_box(word)
            if right > x and bottom > y:
                draw.rectangle((x, y, right - 1, bottom - 1), fill="white")

        words = []
        # Process large images first so nested/overlapping rectangles aren't read twice.
        regions = sorted(page.images, key=lambda obj: obj["width"] * obj["height"], reverse=True)
        for region in regions:
            x, y, right, bottom = pixel_box(region)
            if right <= x or bottom <= y:
                continue
            with image.crop((x, y, right, bottom)) as crop:
                if crop.getcolors(maxcolors=1) is not None:
                    continue
                data = pytesseract.image_to_data(crop, output_type=pytesseract.Output.DICT, timeout=60)
            for i, text in enumerate(data["text"]):
                if text.strip():
                    words.append({
                        "text": text, "x0": left + (x + data["left"][i]) / sx,
                        "top": top + (y + data["top"][i]) / sy,
                        "bottom": top + (y + data["top"][i] + data["height"][i]) / sy,
                    })
            draw.rectangle((x, y, right - 1, bottom - 1), fill="white")
        return words


def scanned_pages(pdf_path):
    info = pdfinfo_from_path(pdf_path, poppler_path=settings.POPPLER_PATH, timeout=30)
    for number in range(1, int(info["Pages"]) + 1):
        yield number, ocr_page(pdf_path, number)
