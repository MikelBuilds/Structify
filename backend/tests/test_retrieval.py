"""Deterministic chunk checks and synthetic PDFs for retrieval evaluation."""
import io
from textwrap import wrap
import unittest

from PIL import Image, ImageDraw, ImageFont

from app.services.retrieval import chunks


def policy_pdf(*pages):
    images = []
    for page in pages:
        image = Image.new("RGB", (1300, 420), "white")
        draw = ImageDraw.Draw(image)
        draw.multiline_text((40, 40), "\n".join(wrap(page, 75)),
                            font=ImageFont.load_default(size=28), fill="black", spacing=10)
        images.append(image)
    output = io.BytesIO()
    images[0].save(output, format="PDF", save_all=True, append_images=images[1:])
    return output.getvalue()


class ChunkTests(unittest.TestCase):
    def test_short_and_long_pages(self):
        self.assertEqual(list(chunks("  Short receipt.  ", 1200, 150)), ["Short receipt."])
        self.assertEqual(list(chunks(" \n ", 1200, 150)), [])
        self.assertEqual(list(chunks("alpha beta\n\ngamma delta", 15, 4)), ["alpha beta", "beta\n\ngamma", "delta"])
        self.assertEqual(list(chunks("abcdefghijkl", 6, 2)), ["abcdef", "efghij", "ijkl"])
        with self.assertRaises(ValueError):
            list(chunks("sample", 5, 5))
