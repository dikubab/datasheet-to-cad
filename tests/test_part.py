import json

import pytest

from d2c import cad, pipeline
from d2c.measure import measure
from d2c.readers import Result
from d2c.readings import Reading, Readings
from d2c.spec import HeaderSpec
from evals.run import score

GOOD = dict(positions=10, pitch=2.54, length=20.0, width=8.8, height=9.0, wall=1.0,
            floor=2.5, key=4.5, pin=0.64, tail=3.2, mating=5.8)


@pytest.mark.parametrize("change", [{}, dict(positions=40, length=60.0, key=3.0), dict(pitch=2.0, pin=0.5, wall=0.8)])
def test_measured_part_matches_its_spec(tmp_path, change):
    spec = HeaderSpec(**GOOD | change)
    assert measure(cad.export_step(spec, tmp_path / "p.step")) == pytest.approx(spec.model_dump(), abs=0.001)


@pytest.mark.parametrize("change, why", [
    (dict(positions=11), "odd number"), (dict(length=11.0), "body length"), (dict(width=4.0), "body width"),
    (dict(mating=8.0), "above the shroud"), (dict(key=19.0), "key slot"), (dict(pin=2.6), "touch"),
])
def test_impossible_parts_are_refused(change, why):
    with pytest.raises(ValueError, match=why):
        HeaderSpec(**GOOD | change)


def test_a_cad_mistake_is_caught(sheets, tmp_path, monkeypatch):
    """Break the CAD step on purpose: the part must not be marked as built."""
    real = pipeline.export_step
    monkeypatch.setattr(pipeline, "export_step",
                        lambda s, p: real(s.model_copy(update={"wall": s.wall + 0.1}), p))
    pdf, truth = sheets["named"]
    report = pipeline.run(pdf, truth["part"], "rules", tmp_path, picture=False)
    assert report["status"] == "needs_review"
    assert any(p.startswith("wall:") for p in report["problems"])


def test_named_sheet_is_built_and_scored(sheets, tmp_path):
    pdf, truth = sheets["named"]
    report = pipeline.run(pdf, truth["part"], "rules", tmp_path)
    assert report["status"] == "built"
    assert (tmp_path / f"{truth['part']}.svg").stat().st_size > 1000
    assert json.loads((tmp_path / f"{truth['part']}.report.json").read_text()) == report
    s = score(truth, report)
    assert s["decision_right"] and s["dimensions_right"] == 1 and not s["wrong_build"]


@pytest.mark.parametrize("kind", ["missing", "lettered"])
def test_incomplete_readings_never_build(sheets, tmp_path, kind):
    pdf, truth = sheets[kind]
    assert pipeline.run(pdf, truth["part"], "rules", tmp_path, picture=False)["status"] == "needs_review"
    assert not list(tmp_path.glob("*.step"))


def test_building_despite_a_conflict_scores_as_a_wrong_build(sheets, tmp_path):
    """The rules reader misses the revision note; the score must say so."""
    pdf, truth = sheets["conflict"]
    s = score(truth, pipeline.run(pdf, truth["part"], "rules", tmp_path, picture=False))
    assert s["wrong_build"] and not s["decision_right"]


def test_reported_conflict_goes_to_review(sheets, tmp_path, monkeypatch):
    pdf, truth = sheets["conflict"]
    rules = pipeline.READERS["rules"]

    def careful(pdf, pages, part):
        found = rules(pdf, pages, part).found.readings
        note = next(p for p in pages if p.number == truth["pages"]["notes"])
        line = next(x for x in note.text.splitlines() if "Rev C" in x)
        value = float(line.split("width ")[1].split()[0])
        return Result(Readings(readings=[*found, Reading(field="width", value=value, unit="mm",
                                                         page=note.number, quote=line)]))

    monkeypatch.setitem(pipeline.READERS, "rules", careful)
    report = pipeline.run(pdf, truth["part"], "rules", tmp_path, picture=False)
    assert list(report["conflicts"]) == ["width"] and score(truth, report)["decision_right"]
