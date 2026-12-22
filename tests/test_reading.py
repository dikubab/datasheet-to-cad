from types import SimpleNamespace

import pytest

from d2c.pdf import Page, read_pages
from d2c.readers import ReaderError, read_with_claude, read_with_rules
from d2c.readings import Reading, Readings, check, printed_on
from d2c.retrieve import retrieve
from d2c.spec import FIELDS
from d2c.synth import KINDS

PAGE = Page(2, "Dimensions\nA Body width 5.90\nB Body height 6.82")


def reading(**changes):
    return Reading(**({"field": "width", "value": 5.9, "unit": "mm", "page": 2, "quote": "A Body width 5.90"} | changes))


@pytest.mark.parametrize("kind", KINDS)
def test_needed_pages_are_retrieved(sheets, kind):
    pdf, truth = sheets[kind]
    kept = {p.number for p in retrieve(read_pages(pdf), truth["part"])}
    assert {truth["pages"][k] for k in ("ordering", "table", "drawing")} <= kept


@pytest.mark.parametrize("kind", ["named", "inch"])
def test_rules_read_the_right_values(sheets, kind):
    pdf, truth = sheets[kind]
    pages = read_pages(pdf)
    checked = check(read_with_rules(pdf, pages, truth["part"]).found, pages)
    assert checked.ready
    assert {f: r.mm for f, r in checked.accepted.items()} == pytest.approx(truth["values"], abs=0.001)


def test_left_out_dimension_is_reported(sheets):
    pdf, truth = sheets["missing"]
    pages = read_pages(pdf)
    checked = check(read_with_rules(pdf, pages, truth["part"]).found, pages)
    assert checked.missing == [f for f, v in truth["values"].items() if v is None]


@pytest.mark.parametrize("bad, why", [
    ({"quote": "A Body width 6.00", "value": 6.0}, "quote not found"),
    ({"value": 5.8}, "value is not in"),
    ({"page": 9}, "not one of the pages"),
    ({"unit": "count"}, "wrong unit"),
    ({"quote": " "}, "quote not found"),
])
def test_unsupported_readings_are_rejected(bad, why):
    checked = check(Readings(readings=[reading(**bad)]), [PAGE])
    assert "width" in checked.missing and why in checked.rejected[0][1]


def test_different_values_are_a_conflict_but_repeats_are_not():
    other = Page(3, "Rev C: Body width 6.30 mm")
    inch = Page(4, "Body width 0.2323 in")
    again = reading(value=0.2323, unit="in", page=4, quote="Body width 0.2323 in")
    assert "width" in check(Readings(readings=[reading(), again]), [PAGE, inch]).accepted
    clash = reading(value=6.3, page=3, quote="Rev C: Body width 6.30 mm")
    assert "width" in check(Readings(readings=[reading(), clash]), [PAGE, other]).conflicts


@pytest.mark.parametrize("quote, found", [("2.5", False), ("54", False), ("Pitch 2.5", False), ("2.54", True), ("Pitch 2.54 mm", True)])
def test_part_of_a_longer_number_is_not_evidence(quote, found):
    """Found on a real datasheet: "2.5" was accepted because the page says 2.54."""
    assert printed_on(quote, "Pitch 2.54 mm, IDC") is found


class FakeClient:
    """Stands in for the API: records the request and returns a prepared answer."""

    def __init__(self, parsed, stop_reason="end_turn", model="claude-opus-5-6"):
        usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=100_000)
        self.reply = SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason, model=model, usage=usage)
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self.parse))

    def parse(self, **request):
        self.request = request
        return self.reply


def test_claude_gets_text_and_image_of_each_page(sheets):
    pdf, truth = sheets["lettered"]
    pages = read_pages(pdf)[:2]
    client = FakeClient(Readings(readings=[]))
    assert read_with_claude(pdf, pages, truth["part"], client).cost_usd == pytest.approx(6.0)
    kinds = [c["type"] for c in client.request["messages"][0]["content"]]
    assert kinds == ["text", "image", "text", "image", "text"]
    assert all(f"- {f}:" in client.request["system"] for f in FIELDS)


def test_refusal_is_an_error_and_unknown_model_has_no_cost(sheets):
    pdf, truth = sheets["named"]
    pages = read_pages(pdf)[:1]
    with pytest.raises(ReaderError, match="refusal"):
        read_with_claude(pdf, pages, truth["part"], FakeClient(None, "refusal"))
    other = FakeClient(Readings(readings=[]), model="another-model")
    assert read_with_claude(pdf, pages, truth["part"], other).cost_usd is None
