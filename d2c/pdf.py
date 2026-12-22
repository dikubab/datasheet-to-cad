"""Read a PDF into pages of text, and render pages as images."""
import io
import math
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pypdfium2


@dataclass(frozen=True)
class Page:
    number: int  # 1-based, as printed
    text: str


def read_pages(path: Path) -> list[Page]:
    with pdfplumber.open(path) as pdf:
        pages = [Page(i, p.extract_text() or "") for i, p in enumerate(pdf.pages, 1)]
    if not any(p.text.strip() for p in pages):
        raise ValueError("no text in this PDF; scanned datasheets are not supported yet")
    return pages


def page_size(path: Path, number: int) -> tuple[float, float]:
    with pypdfium2.PdfDocument(path) as pdf:
        return pdf[number - 1].get_size()


def image_scale(path: Path, number: int) -> float:
    """Pixels per point for the image sent to the model.

    Kept within 1568 px and 1568 patches of 28 px, so no model resizes the image and the
    positions it returns can be used as they are.
    """
    w, h = page_size(path, number)
    scale = 1.5
    while max(w, h) * scale > 1540 or math.ceil(w * scale / 28 + 1) * math.ceil(h * scale / 28 + 1) > 1568:
        scale -= 0.01
    return round(scale, 2)


def render_png(path: Path, number: int, sharper: int = 1) -> bytes:
    """The image sent to the model, or a larger copy of it for people."""
    scale = image_scale(path, number) * sharper
    with pypdfium2.PdfDocument(path) as pdf:
        buffer = io.BytesIO()
        pdf[number - 1].render(scale=scale).to_pil().save(buffer, "PNG")
    return buffer.getvalue()
