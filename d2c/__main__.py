"""python -m d2c demo                                  make sample datasheets in data/
python -m d2c read FILE.pdf PART [--reader claude]   datasheet -> checked 3D part
python -m d2c review REPORTS PDFS                    review page for saved reports"""
import argparse
import sys
from pathlib import Path

import anthropic

from .pipeline import run
from .readers import READERS, ReaderError
from .review import Cases, make_server
from .spec import FIELDS
from .synth import make_dataset


def main() -> int:
    p = argparse.ArgumentParser(prog="d2c", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("demo")
    r = sub.add_parser("read")
    r.add_argument("pdf", type=Path)
    r.add_argument("part")
    r.add_argument("--reader", choices=READERS, default="rules")
    r.add_argument("--out", type=Path, default=Path("out"))
    v = sub.add_parser("review")
    v.add_argument("reports", type=Path)
    v.add_argument("pdfs", type=Path)
    v.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    if a.command == "demo":
        for t in make_dataset(Path("data"), 2):
            print(f"data/{t['id']}.pdf  part {t['part']}")
        return 0
    if a.command == "review":
        cases = Cases(a.reports, a.pdfs)
        if not cases.found:
            print("No reports found with a matching PDF.", file=sys.stderr)
            return 1
        print(f"{len(cases.found)} datasheets to review: http://localhost:{a.port}  (Ctrl-C to stop)", flush=True)
        try:
            make_server(cases, a.port).serve_forever()
        except KeyboardInterrupt:
            return 0
    try:
        rep = run(a.pdf, a.part, a.reader, a.out)
    except (ReaderError, anthropic.AnthropicError, TypeError, ValueError, OSError) as e:
        print(f"Could not read the datasheet: {e}", file=sys.stderr)
        return 1
    print(f"{rep['part']}: {rep['status'].replace('_', ' ').upper()}   (read pages {rep['pages_read']})")
    for f, name in FIELDS.items():
        if f in rep["values_mm"]:
            e = rep["evidence"][f]
            print(f"  {name:22} {rep['values_mm'][f]:>8g}   p.{e['page']}: {e['quote']}")
        elif f in rep["conflicts"]:
            values = "; ".join(f"{c['value']} {c['unit']} (p.{c['page']})" for c in rep["conflicts"][f])
            print(f"  {name:22} CONFLICT   {values}")
        else:
            print(f"  {name:22} NOT FOUND")
    for line in rep["problems"] + [f"rejected {x['field']}: {x['why']}" for x in rep["rejected"]]:
        print("  !", line)
    print("Report:", a.out / f"{a.part}.report.json")
    return 0 if rep["status"] == "built" else 2


if __name__ == "__main__":
    sys.exit(main())
