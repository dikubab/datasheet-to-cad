"""Make synthetic datasheets whose correct answers are known exactly.

Each sheet has several part numbers, a dimension table, a drawing, and pages that try to
mislead (packaging sizes, a mating connector with its own body width). Variations:

  named      the table says what each letter means
  lettered   the table has only letters; their meaning is shown only on the drawing
  inch       as `named`, but only inch values are printed
  missing    as `named`, with one dimension left out
  conflict   as `named`, with a second page giving a different body width
"""
import json
import random
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from .spec import FIELDS, HeaderSpec

KINDS = ("named", "lettered", "inch", "missing", "conflict")
TABLE_FIELDS = [f for f in FIELDS if f not in ("positions", "length")]
W, H = A4


def random_family(rng: random.Random) -> list[HeaderSpec]:
    pitch = rng.choice([1.27, 2.0, 2.54])
    pin = {1.27: 0.4, 2.0: 0.5, 2.54: 0.64}[pitch]
    wall = round(rng.uniform(0.7, 1.2), 2)
    floor = round(rng.uniform(1.5, 2.8), 2)
    mating = round(rng.uniform(4.0, 6.0), 2)
    common = dict(
        pitch=pitch, pin=pin, wall=wall, floor=floor, mating=mating,
        width=round(pitch + pin + 2 * wall + rng.uniform(1.5, 3.5), 2),
        height=round(floor + mating + rng.uniform(0.3, 1.5), 2),
        key=round(rng.uniform(2.0, 2 * pitch + 1.0), 2),
        tail=round(rng.uniform(2.3, 3.8), 2),
    )
    end = rng.uniform(2.0, 4.0)
    counts = sorted(rng.sample([8, 10, 14, 16, 20, 26, 34, 40], 4))
    return [
        HeaderSpec(positions=n, length=round((n / 2 - 1) * pitch + pin + 2 * wall + end, 2), **common)
        for n in counts
    ]


class Sheet:
    def __init__(self, path: Path, series: str):
        self.c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
        self.series, self.page = series, 0

    def start(self, title: str):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.c.setFont("Helvetica-Bold", 15)
        self.c.drawString(20 * mm, H - 22 * mm, title)
        self.c.setFont("Helvetica", 8)
        self.c.drawString(20 * mm, 12 * mm, f"Series {self.series}   Synthetic datasheet for testing")
        self.c.drawRightString(W - 20 * mm, 12 * mm, f"Page {self.page}")
        self.y = H - 32 * mm
        return self.page

    def text(self, *lines: str):
        self.c.setFont("Helvetica", 10)
        for line in lines:
            self.c.drawString(20 * mm, self.y, line)
            self.y -= 6 * mm

    def table(self, rows: list[list[str]]):
        t = Table(rows, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        _, h = t.wrapOn(self.c, W - 40 * mm, H)
        t.drawOn(self.c, 20 * mm, self.y - h)
        self.y -= h + 8 * mm


def dimension(c, x1, y1, x2, y2, label, side):
    """A dimension line with end ticks. `side` moves the label off the line."""
    c.setLineWidth(0.4)
    c.line(x1, y1, x2, y2)
    horizontal = abs(y1 - y2) < 0.01
    for x, y in ((x1, y1), (x2, y2)):
        c.line(x, y - 4, x, y + 4) if horizontal else c.line(x - 4, y, x + 4, y)
    c.setFont("Helvetica-Bold", 11)
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    c.drawCentredString(x, y + side, label) if horizontal else c.drawCentredString(x + side, y - 4, label)


def drawing(c, s: HeaderSpec, letter: dict[str, str]):
    """Top view and end cross-section of an 8-pin body, to scale, labelled with letters only."""
    cols = 4
    length = (cols - 1) * s.pitch + s.pin + 2 * s.wall + 3.0
    k = min(95 * mm / length, 11 * mm)
    c.setLineWidth(1)
    # top view
    x0, y0 = 45 * mm, 163 * mm
    L, B, w = length * k, s.width * k, s.wall * k
    c.rect(x0, y0, L, B)
    c.rect(x0 + w, y0 + w, L - 2 * w, B - 2 * w)
    kx = x0 + (L - s.key * k) / 2
    c.setFillColor(colors.white)
    c.rect(kx, y0, s.key * k, w, fill=1)
    c.setFillColor(colors.black)
    px = [x0 + L / 2 + (i - (cols - 1) / 2) * s.pitch * k for i in range(cols)]
    p = s.pin * k
    for x in px:
        for r in (-0.5, 0.5):
            c.rect(x - p / 2, y0 + B / 2 + r * s.pitch * k - p / 2, p, p, fill=1)
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y0 + B + 5 * mm, "Top view")
    dimension(c, x0, y0 + B + 14 * mm, x0 + L, y0 + B + 14 * mm, letter["length"], 4)
    dimension(c, px[0], y0 + B + 5 * mm, px[1], y0 + B + 5 * mm, letter["pitch"], 4)
    dimension(c, x0 - 9 * mm, y0, x0 - 9 * mm, y0 + B, letter["width"], -10)
    dimension(c, kx, y0 - 6 * mm, kx + s.key * k, y0 - 6 * mm, letter["key"], -13)
    dimension(c, x0 + L + 7 * mm, y0 + B - w, x0 + L + 7 * mm, y0 + B, letter["wall"], 12)
    # end cross-section
    k = min(75 * mm / (s.height + s.tail), 60 * mm / s.width)
    x0, base = 70 * mm, 55 * mm
    B, hgt, w, f, t, p = (v * k for v in (s.width, s.height, s.wall, s.floor, s.tail, s.pin))
    y0 = base + t
    c.setLineWidth(1)
    c.setFillColor(colors.lightgrey)
    c.rect(x0, y0, B, f, fill=1)
    c.rect(x0, y0, w, hgt, fill=1)
    c.rect(x0 + B - w, y0, w, hgt, fill=1)
    c.setFillColor(colors.black)
    top = y0 + f + s.mating * k
    pins = [x0 + B / 2 + r * s.pitch * k for r in (-0.5, 0.5)]
    for x in pins:
        c.rect(x - p / 2, base, p, top - base, fill=1)
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y0 + hgt + 12 * mm, "Section through one pin pair")
    dimension(c, x0 - 9 * mm, y0, x0 - 9 * mm, y0 + hgt, letter["height"], -10)
    dimension(c, x0 - 9 * mm, base, x0 - 9 * mm, y0, letter["tail"], -10)
    dimension(c, x0 + B + 8 * mm, y0, x0 + B + 8 * mm, y0 + f, letter["floor"], 12)
    dimension(c, x0 + B + 20 * mm, y0 + f, x0 + B + 20 * mm, top, letter["mating"], 12)
    dimension(c, pins[1] - p / 2, base - 5 * mm, pins[1] + p / 2, base - 5 * mm, letter["pin"], -13)
    c.setLineWidth(0.2)
    c.line(x0 + B, y0 + f, x0 + B + 22 * mm, y0 + f)
    c.line(pins[1], top, x0 + B + 22 * mm, top)


def make_sheet(path: Path, kind: str, seed: int) -> dict:
    """Write one PDF. Returns the truth: part number, values, gold pages and conflicts."""
    rng = random.Random(f"{kind}-{seed}")
    family = random_family(rng)
    target = rng.choice(family)
    series = f"SBH{rng.randint(100, 999)}"
    part = lambda s: f"{series}-{s.positions:02d}T"  # noqa: E731
    letters = dict(zip([f for f in FIELDS if f != "positions"], rng.sample("ABCDEFGHJKLMNP", 10)))
    inch_only = kind == "inch"
    missing = rng.choice(["wall", "floor", "key", "tail", "mating"]) if kind == "missing" else None
    shown = lambda v: f"{v / 25.4:.4f}" if inch_only else f"{v:.2f}"  # noqa: E731
    unit = "in" if inch_only else "mm"
    pages: dict[str, int] = {}
    d = Sheet(path, series)

    d.start(f"{series} Shrouded Pin Headers")
    d.text("Two-row board-to-cable headers with a polarising key slot.",
           "Features: straight through-hole tails, tin or gold contacts, stackable end to end.",
           "Applications: industrial control, instrumentation, test equipment.")
    d.start("Electrical and environmental ratings")
    d.table([["Rating", "Value"], ["Current per contact", "3.0 A"], ["Withstanding voltage", "500 V AC"],
             ["Insulation resistance", "1000 Mohm"], ["Temperature range", "-40 to +105 C"]])

    def ordering():
        pages["ordering"] = d.start("Ordering information")
        d.text(f"Body length {letters['length']} depends on the number of positions.")
        d.table([["Part number", "Positions", f"{letters['length']} ({unit})", "Pieces per tray"]] +
                [[part(s), str(s.positions), shown(s.length), str(rng.choice([50, 100, 200]))] for s in family])

    def table_page():
        pages["table"] = d.start("Dimensions")
        d.text("General tolerance +/-0.15 mm unless stated. See the outline drawing.")
        rows = [["Dim", unit] if kind == "lettered" else ["Dim", "Description", unit]]
        for f in TABLE_FIELDS:
            if f != missing:
                name = [] if kind == "lettered" else [FIELDS[f]]
                rows.append([letters[f], *name, shown(getattr(target, f))])
        d.table(rows)

    def drawing_page():
        pages["drawing"] = d.start("Outline drawing")
        d.text("Letters refer to the dimension table. Drawing shown with 8 positions.")
        drawing(d.c, target, letters)

    def packaging():
        d.start("Packaging")
        d.table([["Tray", unit], ["Tray length", shown(315)], ["Tray width", shown(135.9)],
                 ["Tray height", shown(12.2)], ["Pocket pitch", shown(16)]])

    def mating_part():
        d.start("Mating connector dimensions")
        d.text("Cable socket used with this series. These are not header dimensions.")
        d.table([["Description", unit], ["Body width", shown(target.width - 2 * target.wall - 0.3)],
                 ["Body height", shown(target.height + 3.1)], ["Pin pitch", shown(target.pitch)]])

    blocks = [ordering, table_page, drawing_page, packaging, mating_part]
    rng.shuffle(blocks)
    for b in blocks:
        b()
    conflicts = []
    if kind == "conflict":
        pages["notes"] = d.start("Header revision notes")
        d.text(f"Rev C header dimensions: Body width {shown(target.width + 0.4)} {unit} for all positions.")
        conflicts = ["width"]
    d.c.save()

    values = target.model_dump()
    if inch_only:
        values = {f: v if f == "positions" else round(float(shown(v)) * 25.4, 4) for f, v in values.items()}
    if missing:
        values[missing] = None
    return {"kind": kind, "seed": seed, "part": part(target), "values": values,
            "conflicts": conflicts, "pages": pages}


def make_dataset(folder: Path, per_kind: int) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    truths = []
    for kind in KINDS:
        for seed in range(per_kind):
            name = f"{kind}-{seed:02d}"
            truth = make_sheet(folder / f"{name}.pdf", kind, seed) | {"id": name}
            (folder / f"{name}.json").write_text(json.dumps(truth, indent=1))
            truths.append(truth)
    return truths
