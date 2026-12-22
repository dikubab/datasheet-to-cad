"""Score each stage separately, so an error can be traced to the stage that caused it.

  python -m evals.run                                  rules reader, free
  python -m evals.run --reader claude --per-kind 1 --yes   real API calls, costs money
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from d2c.pipeline import run
from d2c.readers import READERS, ReaderError
from d2c.readings import SAME
from d2c.synth import KINDS, make_dataset


def score(truth: dict, report: dict) -> dict:
    """Compare one report with the known answers."""
    want = truth["values"]
    got = report["values_mm"]
    gold = {truth["pages"][k] for k in ("ordering", "table", "drawing", "notes") if k in truth["pages"]}
    readable = [f for f, v in want.items() if v is not None and f not in truth["conflicts"]]
    correct = [f for f in readable if f in got and abs(got[f] - want[f]) <= SAME]
    wrong = [f for f in got if want[f] is None or f in truth["conflicts"] or abs(got[f] - want[f]) > SAME]
    should_build = None not in want.values() and not truth["conflicts"]
    built = report["status"] == "built"
    return {
        "pages_found": len(gold & set(report["pages_read"])) / len(gold),
        "dimensions_right": len(correct) / len(readable),
        "values_wrong": len(wrong),
        "cad_mismatch": bool(report["measured_mm"]) and not built,
        "decision_right": built == should_build and not wrong,
        "wrong_build": built and (not should_build or bool(wrong)),
        "cost_usd": report["cost_usd"],
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reader", choices=READERS, default="rules")
    p.add_argument("--per-kind", type=int, default=4, help="datasheets per variation")
    p.add_argument("--yes", action="store_true", help="accept the cost of real API calls")
    a = p.parse_args()
    n = a.per_kind * len(KINDS)
    if a.reader == "claude" and not a.yes:
        print(f"This would send {n} datasheets to the Claude API and cost money. Add --yes to go ahead; "
              "start with --per-kind 1 to see the real cost per datasheet.", file=sys.stderr)
        return 1
    out = Path("out/eval") / a.reader
    rows = defaultdict(list)
    details = []
    for t in make_dataset(out / "sheets", a.per_kind):
        try:
            report = run(out / "sheets" / f"{t['id']}.pdf", t["part"], a.reader, out / t["id"], picture=False)
        except ReaderError as e:  # one bad answer is a failed case; sign-in problems stop the run
            details.append({"id": t["id"], "error": str(e)})
            rows[t["kind"]].append(None)
            continue
        s = score(t, report)
        rows[t["kind"]].append(s)
        details.append({"id": t["id"]} | s)

    mean = lambda good, k, total: sum(float(s[k]) for s in good) / total  # noqa: E731
    print(f"\n{'variation':10} {'sheets':>6} {'pages':>7} {'dims':>7} {'wrong':>6} {'cad':>5} {'decision':>9} {'WRONG BUILD':>12}")
    for kind, ss in [*rows.items(), ("all", [s for v in rows.values() for s in v])]:
        good = [s for s in ss if s]
        print(f"{kind:10} {len(ss):6} {mean(good, 'pages_found', len(ss)):7.0%} "
              f"{mean(good, 'dimensions_right', len(ss)):7.0%} {sum(s['values_wrong'] for s in good):6} "
              f"{sum(s['cad_mismatch'] for s in good):5} {mean(good, 'decision_right', len(ss)):9.0%} "
              f"{sum(s['wrong_build'] for s in good):12}")
    costs = [d["cost_usd"] for d in details if "cost_usd" in d]
    print("cost: " + ("unknown (a fallback model answered)" if None in costs else f"${sum(costs):.4f}"))
    (out / "results.json").write_text(json.dumps(details, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
