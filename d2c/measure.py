"""Measure a finished STEP file, without looking at the spec it was built from.

Lengths come from bounding boxes and from straight probe lines passed through the solid,
so a mistake in cad.py shows up as a difference instead of being repeated here.
"""
from pathlib import Path

import cadquery as cq


def spans(solid: cq.Solid, a: tuple, b: tuple) -> list[tuple[float, float]]:
    """Where the line a->b is inside the solid, as sorted (start, end) distances from a."""
    start = cq.Vector(*a)
    cut = cq.Edge.makeLine(start, cq.Vector(*b)).intersect(solid)
    ends = [sorted((e.startPoint() - start).Length if i == 0 else (e.endPoint() - start).Length
                   for i in range(2)) for e in cut.Edges()]
    return sorted((round(lo, 6), round(hi, 6)) for lo, hi in ends)


def measure(step: Path) -> dict[str, float]:
    solids = cq.importers.importStep(str(step)).solids().vals()
    body = max(solids, key=lambda s: s.BoundingBox().DiagonalLength)
    pins = [s for s in solids if s is not body]
    if len(pins) < 4:
        raise ValueError(f"expected a housing and pins, found {len(solids)} solids")
    b = body.BoundingBox()
    boxes = [p.BoundingBox() for p in pins]
    xs = sorted({round(p.center.x, 4) for p in boxes})
    front = min(p.ymin for p in boxes)
    # Floor: straight down at the centre line between the two rows.
    floor = spans(body, (0, 0, b.zmin - 1), (0, 0, b.zmax + 1))[0][1] - 1
    high = b.zmin + (floor + (b.zmax - b.zmin)) / 2  # halfway up the cavity
    # Wall: along x just above the floor, clear of the pins.
    wall = spans(body, (b.xmin - 1, 0, high), (b.xmax + 1, 0, high))[0][1] - 1
    # Key slot: along x inside the front wall; the gap between its two halves.
    y = b.ymin + wall / 2
    assert y < front, "front wall overlaps the pins"
    halves = spans(body, (b.xmin - 1, y, high), (b.xmax + 1, y, high))
    return {
        "positions": len(pins),
        "pitch": min(q - p for p, q in zip(xs, xs[1:])),
        "length": b.xlen, "width": b.ylen, "height": b.zlen,
        "wall": wall, "floor": floor,
        "key": halves[1][0] - halves[0][1] if len(halves) == 2 else 0.0,
        "pin": max(p.xlen for p in boxes),
        "tail": b.zmin - min(p.zmin for p in boxes),
        "mating": max(p.zmax for p in boxes) - (b.zmin + floor),
    }
