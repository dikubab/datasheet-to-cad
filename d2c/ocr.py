"""A second witness for numbers that exist only in a drawing.

The AI says what a number is and where it is. A separate OCR engine, which is never told the
expected value, reads the same page. The reading counts only if OCR sees that number there.
"""
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pypdfium2

from .pdf import image_scale
from .readings import Reading, numbers

MARGIN = 8.0  # points (about 3 mm) allowed around the place the AI pointed at


@dataclass(frozen=True)
class Token:
    text: str
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in points from the top left
    confidence: float


@lru_cache(maxsize=1)
def engine():
    from rapidocr import RapidOCR  # slow import, only needed for drawings

    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return RapidOCR()


def overlap(a, b) -> float:
    """Shared area as a fraction of the smaller box."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])), 1e-9)


@lru_cache(maxsize=32)
def read_page(pdf: Path, number: int) -> tuple[Token, ...]:
    """OCR the page upright and turned both ways; where readings overlap, keep the surest."""
    with pypdfium2.PdfDocument(pdf) as doc:
        page = doc[number - 1]
        scale = min(4.0, 4000 / max(page.get_size()))
        image = page.render(scale=scale).to_pil().convert("RGB")
    w, h = image.size
    back = {0: lambda x, y: (x, y), 90: lambda x, y: (w - y, x), 270: lambda x, y: (y, h - x)}
    found = []
    for angle, original in back.items():
        r = engine()(np.array(image.rotate(angle, expand=True)))
        for quad, text, score in zip(r.boxes if r.boxes is not None else [], r.txts or [], r.scores or []):
            pts = [original(float(x), float(y)) for x, y in quad]
            xs, ys = [p[0] / scale for p in pts], [p[1] / scale for p in pts]
            found.append(Token(text, (min(xs), min(ys), max(xs), max(ys)), float(score)))
    kept: list[Token] = []
    for t in sorted(found, key=lambda t: -t.confidence):
        if all(overlap(t.box, k.box) < 0.5 for k in kept):
            kept.append(t)
    return tuple(kept)


def drawing_problem(r: Reading, pdf: Path) -> str | None:
    """None if OCR independently sees this number where the AI pointed."""
    if not r.box or len(r.box) != 4:
        return "no position given for a number that is not in the page text"
    s = image_scale(pdf, r.page)
    x1, y1, x2, y2 = (v / s for v in r.box)
    if x2 < x1 or y2 < y1:
        return "impossible position"
    if (x2 - x1) * (y2 - y1) > 10_000:  # about 35 x 35 mm: too vague to be evidence
        return "position is too large to point at one number"
    area = (x1 - MARGIN, y1 - MARGIN, x2 + MARGIN, y2 + MARGIN)
    near = [t for t in read_page(pdf, r.page) if overlap(t.box, area) > 0]
    if any(r.value in numbers(t.text) for t in near):
        return None
    return f"OCR does not confirm it; it reads {[t.text for t in near][:5]} there"
