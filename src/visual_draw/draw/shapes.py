"""Each spec shape as plain geometry in its own units (dots, segments, filled polygons), and the painter that draws it
into a box on the page. Geometry is code, never a model: the same shape always gives the same drawing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import assert_never

from visual_draw.draw.spec import (
    ColourRole,
    CompleteGraph,
    Hypercube,
    OddSquare,
    Polygon,
    Shape,
    TriangularDots,
)

DOT_R = 0.22
"""A dot's radius, in a shape's units (its dot pitch or edge length is 1)."""


@dataclass
class Geometry:
    dots: list[tuple[float, float, ColourRole]] = field(default_factory=list)
    segments: list[tuple[float, float, float, float, ColourRole]] = field(default_factory=list)
    fills: list[tuple[list[tuple[float, float]], ColourRole]] = field(default_factory=list)

    def bbox(self) -> tuple[float, float, float, float]:
        xs, ys = [], []
        for x, y, _ in self.dots:
            xs += [x - DOT_R, x + DOT_R]
            ys += [y - DOT_R, y + DOT_R]
        for x1, y1, x2, y2, _ in self.segments:
            xs += [x1, x2]
            ys += [y1, y2]
        for pts, _ in self.fills:
            xs += [p[0] for p in pts]
            ys += [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def size(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.bbox()
        return x1 - x0, y1 - y0


def _regular(n: int) -> list[tuple[float, float]]:
    """A regular n-gon of circumradius 0.5 with a flat bottom edge (y down, as in SVG)."""
    start = math.pi / 2 + math.pi / n
    return [(0.5 * math.cos(start + 2 * math.pi * k / n), 0.5 * math.sin(start + 2 * math.pi * k / n)) for k in range(n)]


def _hypercube(dim: int, colour: ColourRole, copy: ColourRole) -> Geometry:
    offsets = [(1.0, 0.0), (0.0, 1.0), (0.45, 0.45), (1.25, 0.75)]
    points: list[tuple[float, float]] = [(0.0, 0.0)]
    edges: list[tuple[int, int]] = []
    for d in range(dim):
        dx, dy = offsets[d]
        n = len(points)
        points += [(x + dx, y + dy) for x, y in points]
        edges += [(a + n, b + n) for a, b in edges] + [(i, i + n) for i in range(n)]
    half = len(points) // 2 if dim else 1
    role = lambda i: colour if i < half else copy  # noqa: E731 - the last copy is drawn in its own colour
    geo = Geometry()
    for a, b in edges:
        joins = (a < half) != (b < half)
        geo.segments.append((*points[a], *points[b], "dim" if joins else role(a)))
    geo.dots = [(x, y, role(i)) for i, (x, y) in enumerate(points)]
    return geo


def geometry(shape: Shape) -> Geometry:
    match shape:
        case Polygon(sides=n, colour=c):
            return Geometry(fills=[(_regular(n), c)])
        case CompleteGraph(n=2, colour=c):
            return Geometry(segments=[(0, 0, 1, 0, "ink")], dots=[(0, 0, c), (1, 0, c)])
        case CompleteGraph(n=n, colour=c):
            pts = _regular(n)
            segs = [(*pts[i], *pts[j], "ink") for i in range(n) for j in range(i + 1, n)]
            return Geometry(segments=segs, dots=[(x, y, c) for x, y in pts])  # type: ignore[arg-type]
        case TriangularDots(rows=k, colour=c):
            return Geometry(dots=[(j - r / 2, r * math.sqrt(3) / 2, c) for r in range(k) for j in range(r + 1)])
        case OddSquare(n=n, colour=c, lines=l):
            dots = [(i + 0.5, j + 0.5, c) for i in range(n) for j in range(n)]
            # The inner m×m square sits at the bottom left: its L runs along its top and its right side.
            segs = []
            for m in range(1, n + 1):
                segs += [(0, n - m, m, n - m, l), (m, n - m, m, n, l)]
            return Geometry(dots=dots, segments=segs)  # type: ignore[arg-type]
        case Hypercube(dim=d, colour=c, copy_colour=cp):
            return _hypercube(d, c, cp)
        case _:
            assert_never(shape)


def paint(
    geo: Geometry, x: float, y: float, scale: float, colours: dict[str, str], line_px: float, dot_px: tuple[float, float]
) -> str:
    """SVG for ``geo`` drawn at ``scale`` px per unit, its bounding box's top-left at (x, y). A dot's radius stays
    within ``dot_px`` (min, max): visible on a small screen, never a blob on a big one."""
    x0, y0, _, _ = geo.bbox()
    px = lambda u, v: (round(x + (u - x0) * scale, 2), round(y + (v - y0) * scale, 2))  # noqa: E731
    out = []
    for pts, role in geo.fills:
        path = " ".join(f"{a},{b}" for a, b in (px(*p) for p in pts))
        out.append(f'<polygon points="{path}" fill="{colours[role]}" stroke="{colours["ink"]}" stroke-width="{line_px}"/>')
    for x1, y1, x2, y2, role in geo.segments:
        (a, b), (c, d) = px(x1, y1), px(x2, y2)
        out.append(
            f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="{colours[role]}" stroke-width="{line_px}" '
            'stroke-linecap="round"/>'
        )
    r = round(min(max(DOT_R * scale, dot_px[0]), dot_px[1]), 2)
    for u, v, role in geo.dots:
        cx, cy = px(u, v)
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{colours[role]}"/>')
    return "\n".join(out)
