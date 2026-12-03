from operator import itemgetter

from app.services.ocr_service import image_words, ocr_page


def merge_words(words):
    """Order horizontal text by line centre, then left-to-right within a line."""
    def center(word):
        return (word["top"] + word["bottom"]) / 2

    lines = []
    for word in sorted(words, key=center):
        tolerance = max(3, (word["bottom"] - word["top"]) / 2)
        if not lines or center(word) - center(lines[-1][0]) > tolerance:
            lines.append([])
        lines[-1].append(word)
    return "\n".join(
        " ".join(word["text"] for word in sorted(line, key=itemgetter("x0")))
        for line in lines
    )


def extract_page(pdf_path, page):
    native = page.extract_text().strip()
    if not native:
        return ocr_page(pdf_path, page.page_number), "scanned"
    if page.images:
        words = page.extract_words()
        extra = image_words(pdf_path, page, words)
        if extra:
            return merge_words(words + extra), "mixed"
    return native, "digital"
