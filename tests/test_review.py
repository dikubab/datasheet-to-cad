import http.client
import json
import threading

import pytest

from d2c import pipeline
from d2c.pipeline import NOT_SUPPORTED
from d2c.review import Cases, approve, calculate, make_server, resolve


@pytest.fixture
def case(sheets, tmp_path):
    """The datasheet with one dimension left out: (report, truth, folder, missing field)."""
    pdf, truth = sheets["missing"]
    report = pipeline.run(pdf, truth["part"], "rules", tmp_path / "a", picture=False)
    return report, truth, tmp_path, report["missing"][0]


SMALL = {"wall": "0.8", "floor": "1.5", "key": "2", "tail": "3", "mating": "4"}


def fill(field, **more):
    return {field: {"use": "typed", "entry": SMALL[field], "reason": "measured a sample"} | more}


def test_calculations():
    assert calculate(" 2.54*17+7.62 ") == 50.8 and calculate("(50.8-48.26)/2") == 1.27
    for bad in ["", "abc", "__import__('os')", "2**9", "1/0", "True", "9" * 100, "2;3"]:
        with pytest.raises(ValueError):
            calculate(bad)


def test_missing_dimension_needs_a_value_and_a_reason(case):
    report, _, _, field = case
    assert list(resolve(report, {})[1]) == [field]
    assert "where" in resolve(report, fill(field, reason=" "))[1][field]
    assert resolve(report, fill(field))[1:] == ({}, [])


def test_the_page_cannot_invent_a_datasheet_value(case):
    report, _, _, field = case
    for c in [{"use": "datasheet", "value": 3}, {"use": "option", "index": 0}, {"use": "other"}]:
        assert field in resolve(report, {field: c})[1]


def test_conflict_options(case):
    report, *_ = case
    option = {"field": "width", "unit": "mm", "page": 1, "quote": "q"}
    report["conflicts"]["width"] = [option | {"value": 8.8}, option | {"value": 9.1}]
    del report["values_mm"]["width"]
    assert "width" in resolve(report, {})[1]
    assert "width" in resolve(report, {"width": {"use": "option", "index": 2}})[1]
    assert resolve(report, {"width": {"use": "option", "index": 1}})[0]["width"]["value"] == 9.1


def test_approval_builds_records_and_keeps_the_report(case):
    report, _, folder, field = case
    before = (folder / "a" / f"{report['part']}.report.json").read_text()
    with pytest.raises(ValueError, match="name"):
        approve(report, fill(field), " ", folder / "a" / "approved")
    r = approve(report, fill(field), "Test Engineer", folder / "a" / "approved")
    assert r["status"] == "approved" and r["decisions"][field]["source"] == "engineer"
    assert r["measured_mm"][field] == pytest.approx(float(SMALL[field]), abs=0.001)
    assert (folder / "a" / "approved" / f"{report['part']}.step").is_file()
    assert (folder / "a" / f"{report['part']}.report.json").read_text() == before


def test_impossible_or_unsupported_parts_cannot_be_approved(case):
    report, _, folder, field = case
    with pytest.raises(ValueError, match="cannot fill two rows"):
        approve(report, fill(field) | {"positions": {"use": "typed", "entry": "9", "reason": "x"}}, "T", folder / "x")
    report["problems"] = [NOT_SUPPORTED]
    with pytest.raises(ValueError, match="board-soldered"):
        approve(report, fill(field), "T", folder / "x")
    assert not (folder / "x").exists()


def test_server(case, sheets):
    report, _, folder, field = case
    server = make_server(Cases(folder, sheets["missing"][0].parent), 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port)
        c.request("POST" if body else "GET", path, body and json.dumps(body), {"Content-Type": "application/json"} | headers)
        r = c.getresponse()
        return r.status, r.read()

    try:
        assert call("/")[0] == 200
        assert json.loads(call("/api/cases")[1])[0]["part"] == report["part"]
        detail = json.loads(call("/api/cases/0")[1])
        assert call(f"/pages/0/{detail['pages'][0]['number']}")[1].startswith(b"\x89PNG")
        assert call("/pages/0/999")[0] == call("/files/0/step")[0] == call("/files/0/..%2F..")[0] == call("/api/cases/9")[0] == 404
        assert call("/api/cases", Host="evil.example")[0] == 403
        assert call("/api/cases/0/approve", {"choices": {}, "reviewer": "T"})[0] == 400
        assert call("/api/cases/0/approve", {"choices": {}}, **{"Content-Type": "text/plain"})[0] == 400
        assert call("/api/cases/0/approve", {"choices": fill(field), "reviewer": "T"})[0] == 200
        assert call("/files/0/step")[1].startswith(b"ISO-10303-21")
    finally:
        server.shutdown()
