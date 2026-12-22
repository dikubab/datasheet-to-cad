"""What a reader (AI or rules) reports, and the checks applied before anything is built."""
import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .pdf import Page
from .spec import FIELDS

FieldName = Literal[tuple(FIELDS)]
SAME = 0.02  # mm; two readings closer than this agree (covers inch rounding)


class Reading(BaseModel):
    """One number found in the datasheet, with its evidence."""

    model_config = ConfigDict(extra="forbid")

    field: FieldName
    value: float = Field(description="The number exactly as printed, not converted")
    unit: Literal["mm", "in", "count"]
    page: int = Field(description="Page number where the value is printed")
    quote: str = Field(description="The printed line containing the value, copied exactly")
    box: list[float] | None = Field(
        default=None, description="[x1, y1, x2, y2] around the printed number, in pixels of that page's image")

    @property
    def mm(self) -> float:
        return self.value * 25.4 if self.unit == "in" else self.value


class Readings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    readings: list[Reading]
    soldered_header: bool = Field(
        default=True, description="True only if this part is a straight header whose pins are "
        "soldered through a circuit board; false for cable-mounted, right-angle or surface-mount parts")


def numbers(text: str) -> list[float]:
    """Numbers printed in the text, without tolerances: "8.3±0.15" gives 8.3."""
    return [float(n) for n in re.findall(r"(?<![\d.])(?:\d+\.\d+|\.\d+|\d+)", re.sub(r"(±|\+/-)\s*[\d.]+", " ", text))]


def printed_on(quote: str, text: str) -> bool:
    """Is the quote in the text, without cutting a number short ("2.5" is not in "2.54")?"""
    flat = lambda s: " ".join(s.split()).lower()  # noqa: E731
    q = flat(quote)
    return bool(q) and re.search(rf"(?<![\d.]){re.escape(q)}(?!\.?\d)" if q[0].isdigit()
                                 else rf"{re.escape(q)}(?!\.?\d)", flat(text)) is not None


def problem(r: Reading, pages: dict[int, Page]) -> str | None:
    """Is this reading possible at all? (The evidence is checked separately.)"""
    if (r.unit == "count") != (r.field == "positions"):
        return f"wrong unit '{r.unit}'"
    if r.page not in pages:
        return f"page {r.page} was not one of the pages read"
    return None


def text_problem(r: Reading, pages: dict[int, Page]) -> str | None:
    """Is the quote really in the page text, and does it really contain the value?"""
    if not printed_on(r.quote, pages[r.page].text):
        return f"quote not found on page {r.page}"
    if r.value not in numbers(r.quote):
        return "value is not in the quoted text"
    return None


class Checked(BaseModel):
    accepted: dict[str, Reading] = {}
    missing: list[str] = []
    conflicts: dict[str, list[Reading]] = {}
    rejected: list[tuple[Reading, str]] = []
    from_drawing: set[str] = set()  # confirmed by OCR because the page text does not have them

    @property
    def ready(self) -> bool:
        """Build only when every dimension has exactly one supported value."""
        return not (self.missing or self.conflicts)


def check(found: Readings, pages: list[Page],
          drawing_problem: Callable[[Reading], str | None] | None = None) -> Checked:
    by_number = {p.number: p for p in pages}
    out = Checked()
    good: dict[str, list[Reading]] = {f: [] for f in FIELDS}
    for r in found.readings:
        why = problem(r, by_number)
        if not why and (why := text_problem(r, by_number)) and drawing_problem:
            why = drawing_problem(r)
            if not why:
                out.from_drawing.add(r.field)
        if why:
            out.rejected.append((r, why))
        else:
            good[r.field].append(r)
    for f, rs in good.items():
        if not rs:
            out.missing.append(f)
        elif max(r.mm for r in rs) - min(r.mm for r in rs) > SAME:
            out.conflicts[f] = rs
        else:
            out.accepted[f] = rs[0]
    return out
