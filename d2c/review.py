"""An engineer's review: settle conflicts, fill gaps with a reason, approve, build.

The page only sends choices. Every value is looked up or calculated here, and the AI's original
report is never changed: approvals are written next to it in `approved/`.
"""
import ast
import json
import operator
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from pydantic import ValidationError

from .pdf import image_scale, page_size, render_png
from .pipeline import NOT_SUPPORTED, build, spec_problems
from .spec import FIELDS, HeaderSpec

OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def calculate(entry: str) -> float:
    """A number or simple arithmetic, so "2.54*17+7.62" can be typed as the datasheet prints it."""
    def value(n: ast.AST) -> float:
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in OPERATORS:
            return OPERATORS[type(n.op)](value(n.left), value(n.right))
        raise ValueError
    try:
        if len(entry) > 80:
            raise ValueError
        return round(value(ast.parse(entry.strip(), mode="eval").body), 4)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError):
        raise ValueError("enter a number or simple arithmetic, such as 2.54*17+7.62") from None


def mm(reading: dict) -> float:
    return round(reading["value"] * 25.4 if reading["unit"] == "in" else reading["value"], 4)


def resolve(report: dict, choices: dict) -> tuple[dict, dict, list[str]]:
    """Turn choices into decisions. Returns decisions, errors by field, and part problems."""
    decisions, errors = {}, {}
    for f in FIELDS:
        c = choices.get(f) or {}
        accepted, options = f in report["values_mm"], report["conflicts"].get(f, [])
        try:
            match c.get("use", "datasheet" if accepted else None):
                case "datasheet" if accepted:
                    decisions[f] = {"value": report["values_mm"][f], "source": "datasheet"} | report["evidence"][f]
                case "option" if type(c.get("index")) is int and 0 <= c["index"] < len(options):
                    o = options[c["index"]]
                    decisions[f] = {"value": mm(o), "source": "chosen from conflict", "page": o["page"],
                                    "quote": o["quote"], "options": [mm(x) for x in options]}
                case "typed":
                    v = calculate(str(c.get("entry", "")))
                    reason = str(c.get("reason", "")).strip()
                    if not reason:
                        raise ValueError("say where this value comes from")
                    if f == "positions" and v != int(v):
                        raise ValueError("the number of pins must be a whole number")
                    decisions[f] = {"value": v, "source": "engineer", "entry": str(c["entry"]).strip(), "reason": reason[:500]}
                    if accepted:
                        decisions[f]["replaced"] = report["values_mm"][f]
                case _:
                    raise ValueError("choose one of the values" if options else "not in the datasheet reading; enter a value")
        except ValueError as e:
            errors[f] = str(e)
    problems = [NOT_SUPPORTED] if NOT_SUPPORTED in report["problems"] else []
    if not errors and not problems:
        try:
            HeaderSpec(**{f: d["value"] for f, d in decisions.items()})
        except ValidationError as e:
            problems = spec_problems(e)
    return decisions, errors, problems


def approve(report: dict, choices: dict, reviewer: str, folder: Path) -> dict:
    """Build and record an approval. Raises ValueError if anything is unresolved."""
    decisions, errors, problems = resolve(report, choices)
    if not reviewer.strip():
        raise ValueError("enter your name")
    if errors or problems:
        raise ValueError("; ".join([f"{FIELDS[f]}: {e}" for f, e in errors.items()] + problems))
    folder.mkdir(parents=True, exist_ok=True)
    measured, mismatches = build(HeaderSpec(**{f: d["value"] for f, d in decisions.items()}), folder, report["part"])
    record = {
        "part": report["part"], "datasheet": report["datasheet"], "reader": report["reader"],
        "status": "mismatch" if mismatches else "approved", "reviewer": reviewer.strip()[:100],
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "decisions": decisions, "measured_mm": measured, "problems": mismatches,
    }
    (folder / f"{report['part']}.review.json").write_text(json.dumps(record, indent=2))
    return record


class Cases:
    """The saved reports in one folder, with the PDFs they came from."""

    def __init__(self, reports: Path, pdfs: Path):
        self.found = {}
        for path in sorted(reports.rglob("*.report.json")):
            report = json.loads(path.read_text())
            pdf = pdfs / report["datasheet"]
            if pdf.is_file():
                self.found[str(len(self.found))] = (path, report, pdf)

    def summary(self) -> list[dict]:
        rows = []
        for i, (path, r, _) in self.found.items():
            done = path.parent / "approved" / f"{r['part']}.review.json"
            status = json.loads(done.read_text())["status"] if done.is_file() else r["status"]
            if NOT_SUPPORTED in r["problems"]:
                status = "unsupported"
            rows.append({"id": i, "part": r["part"], "datasheet": r["datasheet"], "status": status})
        return rows

    def detail(self, i: str) -> dict:
        path, r, pdf = self.found[i]
        used = {e["page"] for e in r["evidence"].values()} | {o["page"] for c in r["conflicts"].values() for o in c}
        pages = []
        for n in sorted(used | set(r["pages_read"])):
            w, h = page_size(pdf, n)
            s = image_scale(pdf, n)
            pages.append({"number": n, "width": w * s, "height": h * s, "used": n in used})
        done = path.parent / "approved" / f"{r['part']}.review.json"
        return {"id": i, "report": r, "fields": FIELDS, "pages": pages,
                "unsupported": NOT_SUPPORTED in r["problems"],
                "options": {f: [mm(o) for o in c] for f, c in r["conflicts"].items()},
                "approval": json.loads(done.read_text()) if done.is_file() else None}


def make_server(cases: Cases, port: int) -> ThreadingHTTPServer:
    lock = threading.Lock()  # the PDF and CAD libraries are not thread-safe
    page = Path(__file__).with_name("review.html")

    class Handler(BaseHTTPRequestHandler):
        def send(self, code: int, body: bytes, kind: str, **headers):
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", **headers}.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(body)

        def reply(self, data, code: int = 200):
            self.send(code, json.dumps(data).encode(), "application/json")

        def local(self) -> bool:
            """Refuse other websites that try to reach this server through the browser."""
            return self.headers.get("Host", "").rsplit(":", 1)[0] in ("localhost", "127.0.0.1")

        def handle_safely(self, action):
            if not self.local():
                return self.reply({"error": "local use only"}, 403)
            try:
                with lock:
                    action()
            except (KeyError, IndexError):
                self.reply({"error": "not found"}, 404)
            except ValueError as e:
                self.reply({"error": str(e)}, 400)

        def do_GET(self):
            self.handle_safely(self.get)

        def do_POST(self):
            self.handle_safely(self.post)

        def get(self):
            parts = [unquote(p) for p in self.path.split("?")[0].strip("/").split("/")]
            match parts:
                case [""]:
                    self.send(200, page.read_bytes(), "text/html; charset=utf-8")
                case ["api", "cases"]:
                    self.reply(cases.summary())
                case ["api", "cases", i]:
                    self.reply(cases.detail(i))
                case ["pages", i, n] if n.isdigit():
                    pdf = cases.found[i][2]
                    if int(n) not in [p["number"] for p in cases.detail(i)["pages"]]:
                        raise KeyError(n)
                    self.send(200, render_png(pdf, int(n), sharper=2), "image/png")
                case ["files", i, "step" | "svg" as kind]:
                    path, r, _ = cases.found[i]
                    f = path.parent / "approved" / f"{r['part']}.{kind}"
                    if not f.is_file():
                        raise KeyError(kind)
                    if kind == "svg":
                        self.send(200, f.read_bytes(), "image/svg+xml")
                    else:
                        name = "".join(c if c.isalnum() or c in "-_" else "_" for c in r["part"])
                        self.send(200, f.read_bytes(), "model/step",
                                  Content_Disposition=f'attachment; filename="{name}.step"')
                case _:
                    raise KeyError(self.path)

        def post(self):
            if self.headers.get("Content-Type") != "application/json":
                raise ValueError("send JSON")
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size < 100_000:
                raise ValueError("request is empty or too large")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get("choices"), dict) \
                    or not all(isinstance(c, dict) for c in body["choices"].values()):
                raise ValueError("choices are missing")
            match self.path.strip("/").split("/"):
                case ["api", "cases", i, "check"]:
                    decisions, errors, problems = resolve(cases.found[i][1], body["choices"])
                    self.reply({"values": {f: d["value"] for f, d in decisions.items()},
                                "errors": errors, "problems": problems})
                case ["api", "cases", i, "approve"]:
                    path, report, _ = cases.found[i]
                    self.reply(approve(report, body["choices"], str(body.get("reviewer", "")), path.parent / "approved"))
                case _:
                    raise KeyError(self.path)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
