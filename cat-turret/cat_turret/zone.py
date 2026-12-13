"""Is the cat on the carpet? We test where its paws are: the bottom-centre of its bounding box."""
from __future__ import annotations

Point = tuple[float, float]
Box = tuple[float, float, float, float]   # x1, y1, x2, y2 in pixels


def point_in_polygon(pt: Point, polygon: list[list[float]] | list[Point]) -> bool:
    """Ray casting. Points exactly on an edge may go either way, which is fine for this job."""
    if len(polygon) < 3:
        return False
    x, y = pt
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside
    return inside


def paws(box: Box) -> Point:
    x1, _, x2, y2 = box
    return ((x1 + x2) / 2.0, y2)


def on_carpet(box: Box, carpet: list[list[float]]) -> bool:
    """True when the paws are on the carpet. Also checks a little inside the bottom corners, so a cat standing
    half on the carpet counts once most of its weight is there."""
    x1, y1, x2, y2 = box
    h = y2 - y1
    w = x2 - x1
    foot_y = y2 - 0.05 * h
    probes = [paws(box), (x1 + 0.25 * w, foot_y), (x2 - 0.25 * w, foot_y)]
    return sum(point_in_polygon(p, carpet) for p in probes) >= 2
