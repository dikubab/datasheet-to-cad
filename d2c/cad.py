"""Build the header from its spec. The seating plane is z = 0; tails point down."""
from pathlib import Path

import cadquery as cq

from .spec import HeaderSpec


def pin_centres(s: HeaderSpec) -> list[tuple[float, float]]:
    return [((c - (s.columns - 1) / 2) * s.pitch, (r - 0.5) * s.pitch)
            for r in range(2) for c in range(s.columns)]


def block(x: float, y: float, z0: float, z1: float, at=(0.0, 0.0)) -> cq.Workplane:
    return cq.Workplane("XY", origin=(*at, z0)).rect(x, y).extrude(z1 - z0)


def housing(s: HeaderSpec) -> cq.Workplane:
    body = block(s.length, s.width, 0, s.height)
    cavity = block(s.length - 2 * s.wall, s.width - 2 * s.wall, s.floor, s.height)
    key = block(s.key, s.wall, s.floor, s.height, at=(0, -(s.width - s.wall) / 2))
    slots = (cq.Workplane("XY").pushPoints(pin_centres(s)).rect(s.pin, s.pin).extrude(s.floor))
    return body.cut(cavity).cut(key).cut(slots)


def pins(s: HeaderSpec) -> cq.Workplane:
    return (cq.Workplane("XY", origin=(0, 0, -s.tail)).pushPoints(pin_centres(s))
            .rect(s.pin, s.pin).extrude(s.tail + s.floor + s.mating))


def export_step(s: HeaderSpec, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    (cq.Assembly(name="header")
     .add(housing(s), name="housing", color=cq.Color(0.12, 0.12, 0.14))
     .add(pins(s), name="pins", color=cq.Color(0.85, 0.65, 0.2))
     .export(str(path)))
    return path


def export_picture(step: Path, path: Path) -> Path:
    shape = cq.importers.importStep(str(step)).combine().val()
    turned = shape.rotate((0, 0, 0), (0, 0, 1), 30).rotate((0, 0, 0), (1, 0, 0), -50)
    cq.exporters.export(cq.Workplane(turned), str(path), opt={
        "projectionDir": (0, 0, 1), "showHidden": False, "showAxes": False,
        "width": 900, "height": 560, "marginLeft": 60, "marginTop": 40})
    svg = path.read_text()
    path.write_text(svg.replace("<g ", '<rect width="100%" height="100%" fill="white"/>\n    <g ', 1))
    return path
