"""PDF -> pages -> readings -> checks -> STEP -> measurement -> report."""
import json
from pathlib import Path

from pydantic import ValidationError

from .cad import export_picture, export_step
from .measure import measure
from .ocr import drawing_problem
from .pdf import read_pages
from .readers import READERS
from .readings import SAME, check
from .retrieve import retrieve
from .spec import HeaderSpec


NOT_SUPPORTED = "not a straight board-soldered header; this version cannot build it"


def spec_problems(e: ValidationError) -> list[str]:
    return [(f"{x['loc'][0]}: " if x["loc"] else "") + x["msg"].removeprefix("Value error, ") for x in e.errors()]


def build(spec: HeaderSpec, folder: Path, part: str, picture: bool = True) -> tuple[dict, list[str]]:
    """Write the STEP file, then measure it. Returns the measurements and any mismatches."""
    step = export_step(spec, folder / f"{part}.step")
    measured = measure(step)
    if picture:
        export_picture(step, folder / f"{part}.svg")
    return {f: round(v, 4) for f, v in measured.items()}, [
        f"{f}: wanted {getattr(spec, f):.3f}, finished part {v:.3f}"
        for f, v in measured.items() if abs(v - getattr(spec, f)) > SAME]


def run(pdf: Path, part: str, reader: str, out: Path, picture: bool = True, **options) -> dict:
    """Returns the report. status is 'built' or 'needs_review'; a part is never guessed."""
    pages = read_pages(pdf)
    kept = retrieve(pages, part)
    result = READERS[reader](pdf, kept, part, **options)
    checked = check(result.found, kept, lambda r: drawing_problem(r, pdf))
    report = {
        "part": part, "datasheet": pdf.name, "reader": reader, "status": "needs_review",
        "pages_read": [p.number for p in kept], "cost_usd": result.cost_usd,
        "values_mm": {f: round(r.mm, 4) for f, r in checked.accepted.items()},
        "evidence": {f: {"page": r.page, "quote": r.quote, "box": r.box,
                         "confirmed_by": "ocr" if f in checked.from_drawing else "text"}
                     for f, r in checked.accepted.items()},
        "missing": checked.missing,
        "conflicts": {f: [r.model_dump() for r in rs] for f, rs in checked.conflicts.items()},
        "rejected": [{"why": why} | r.model_dump() for r, why in checked.rejected],
        "problems": [], "measured_mm": {},
    }
    if not result.found.soldered_header:
        report["problems"] = [NOT_SUPPORTED]
    elif checked.ready:
        try:
            spec = HeaderSpec(**{f: r.mm for f, r in checked.accepted.items()})
        except ValidationError as e:
            report["problems"] = spec_problems(e)
        else:
            report["measured_mm"], report["problems"] = build(spec, out, part, picture)
            if not report["problems"]:
                report["status"] = "built"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{part}.report.json").write_text(json.dumps(report, indent=2))
    return report
