"""The drawing check must confirm real numbers and refuse everything else."""
import io

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import pypdfium2
from d2c import pipeline
from d2c.ocr import drawing_problem
from d2c.pdf import image_scale, read_pages
from d2c.readers import Result
from d2c.readings import Reading, Readings, check, numbers

SIZE = (400, 400)
#            value printed      x    y   turned (points, from the top left)
PRINTED = {"8.85±0.10": (100, 100, False), "9.10": (300, 100, False), "3.00": (100, 300, True), "4.50": (300, 300, False)}


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    """A page whose drawing is a picture, so none of its numbers are in the text."""
    folder = tmp_path_factory.mktemp("ocr")
    c = canvas.Canvas(str(folder / "drawing.pdf"), pagesize=SIZE)
    c.setFont("Helvetica", 11)
    for text, (x, y, turned) in PRINTED.items():
        c.saveState()
        c.translate(x, SIZE[1] - y)
        c.rotate(90 if turned else 0)
        c.drawCentredString(0, 0, text)
        c.restoreState()
    c.save()
    with pypdfium2.PdfDocument(folder / "drawing.pdf") as d:
        picture = io.BytesIO()
        d[0].render(scale=4).to_pil().save(picture, "PNG")
    c = canvas.Canvas(str(folder / "scan.pdf"), pagesize=SIZE)
    c.drawImage(ImageReader(Image.open(picture)), 0, 0, *SIZE)
    c.drawString(20, 20, "Outline drawing")
    c.save()
    return folder / "scan.pdf"


def at(pdf, value, x, y, half=15, **more):
    s = image_scale(pdf, 1)
    box = [(x - half) * s, (y - half) * s, (x + half) * s, (y + half) * s]
    return Reading(**{"field": "width", "value": value, "unit": "mm", "page": 1, "quote": str(value), "box": box} | more)


@pytest.mark.parametrize("value, x, y", [(8.85, 100, 100), (9.1, 300, 100), (3.0, 100, 300), (4.5, 300, 300)])
def test_numbers_in_a_picture_are_confirmed(pdf, value, x, y):
    assert drawing_problem(at(pdf, value, x, y), pdf) is None


@pytest.mark.parametrize("value, x, y, more", [
    (8.58, 100, 100, {}),               # misread digits
    (8.8, 100, 100, {}),                # only part of the number
    (0.1, 100, 100, {}),                # the tolerance, not the size
    (9.1, 100, 100, {}),                # printed, but somewhere else
    (4.5, 200, 200, {}),                # nothing there
    (9.1, 300, 100, {"box": None}),     # no position
    (9.1, 200, 200, {"half": 200}),     # "somewhere on the page"
])
def test_everything_else_is_refused(pdf, value, x, y, more):
    assert drawing_problem(at(pdf, value, x, y, **more), pdf)


def test_check_uses_ocr_only_when_the_text_fails(pdf):
    found = Readings(readings=[at(pdf, 8.85, 100, 100)])
    pages = read_pages(pdf)
    assert "width" in check(found, pages).missing
    checked = check(found, pages, lambda r: drawing_problem(r, pdf))
    assert "width" in checked.accepted and checked.from_drawing == {"width"}


def test_numbers_ignore_tolerances_and_accept_inch_style():
    assert numbers(".346 [8.80]") == [0.346, 8.8]
    assert numbers("8.3±0.15") == [8.3] and numbers("5.90 +/-0.15") == [5.9]


def test_unsupported_part_type_is_never_built(sheets, tmp_path, monkeypatch):
    pdf, truth = sheets["named"]
    rules = pipeline.READERS["rules"]
    monkeypatch.setitem(pipeline.READERS, "rules", lambda *a: Result(
        rules(*a).found.model_copy(update={"soldered_header": False})))
    report = pipeline.run(pdf, truth["part"], "rules", tmp_path, picture=False)
    assert report["status"] == "needs_review" and "board-soldered" in report["problems"][0]
    assert not list(tmp_path.glob("*.step"))
