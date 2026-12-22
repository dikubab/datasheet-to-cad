"""Try real datasheets (not included; download them from the sources in real_truth.json).

  python -m evals.real --yes          Claude on data/real/*.pdf, costs money
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from d2c.pipeline import run
from d2c.readings import SAME
from d2c.spec import FIELDS

TRUTH = json.loads((Path(__file__).parent / "real_truth.json").read_text())


def verdicts(t: dict, report: dict) -> dict[str, str]:
    """What happened to each dimension, including good readings our own checks threw away."""
    mm = lambda r: r["value"] * 25.4 if r["unit"] == "in" else r["value"]  # noqa: E731
    out = {}
    for f in FIELDS:
        right = lambda v: any(abs(v - w) <= SAME for w in t["printed"].get(f, []))  # noqa: E731,B023
        dropped = [mm(r) for r in report["rejected"] if r["field"] == f]
        if f in report["conflicts"]:
            values = [mm(c) for c in report["conflicts"][f]]
            out[f] = "conflict, all printed" if all(map(right, values)) else f"conflict with a wrong value {values}"
        elif f in report["values_mm"]:
            v = report["values_mm"][f]
            out[f] = "right" if right(v) else ("WRONG" if f in t["printed"] else "NOT PRINTED") + f" {v}"
        elif dropped:
            out[f] = "right but rejected" if all(map(right, dropped)) else f"bad reading, rejected {dropped}"
        else:
            out[f] = "missed" if f in t["printed"] else "correctly left out"
    return out


def one(t: dict, reader: str) -> tuple[dict, dict]:
    try:
        return t, run(Path(f"data/real/{t['id']}.pdf"), t["part"], reader, Path("out/real") / t["id"])
    except Exception as e:  # keep the other paid results
        return t, {"error": f"{type(e).__name__}: {e}"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reader", default="claude")
    p.add_argument("--yes", action="store_true")
    a = p.parse_args()
    if a.reader == "claude" and not a.yes:
        print("This calls the Claude API and costs money. Add --yes to go ahead.", file=sys.stderr)
        return 1
    with ProcessPoolExecutor(4) as pool:
        results = list(pool.map(one, TRUTH, [a.reader] * len(TRUTH)))
    for t, r in results:
        if "error" in r:
            print(f"\n{t['id']}: {r['error']}")
            continue
        print(f"\n{t['id']} {t['part']}: {r['status']}, pages {r['pages_read']} "
              f"(needed {t['page']}), cost {r['cost_usd']}")
        for f, v in verdicts(t, r).items():
            print(f"  {f:10} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
