"""Each spec shape as plain geometry in its own units (dots, segments, filled polygons), and the painter that draws it
into a box on the page. Geometry is code, never a model: the same shape always gives the same drawing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import assert_never

from visual_draw.draw.scene import Prim
from visual_draw.draw.spec import (
    ColourRole,
    CompleteGraph,
    HexagonalDots,
    Hypercube,
    KochSnowflake,
    LibraryShape,
    OddSquare,
    Polygon,
    StackedSquares,
    StackedTriangles,
    TriangularDots,
)

H = math.sqrt(3) / 2
"""The height of a unit equilateral triangle."""

DOT_R = 0.22
"""A dot's radius, in a shape's units (its dot pitch or edge length is 1)."""


@dataclass
class Geometry:
    dots: list[tuple[float, float, ColourRole]] = field(default_factory=list)
    segments: list[tuple[float, float, float, float, ColourRole]] = field(default_factory=list)
    fills: list[tuple[list[tuple[float, float]], ColourRole]] = field(default_factory=list)
    outlines: list[tuple[list[tuple[float, float]], ColourRole]] = field(default_factory=list)
    """Closed shapes drawn as a line only, unfilled."""

    def bbox(self) -> tuple[float, float, float, float]:
        xs, ys = [], []
        for x, y, _ in self.dots:
            xs += [x - DOT_R, x + DOT_R]
            ys += [y - DOT_R, y + DOT_R]
        for x1, y1, x2, y2, _ in self.segments:
            xs += [x1, x2]
            ys += [y1, y2]
        for pts, _ in [*self.fills, *self.outlines]:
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


def _koch(steps: int) -> list[tuple[float, float]]:
    """The snowflake's outline, clockwise from its bottom-left corner (y down: the first triangle points up)."""
    pts = [(0.0, 0.0), (0.5, -H), (1.0, 0.0)]
    for _ in range(steps):
        out = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
            dx, dy = (bx - ax) / 3, (by - ay) / 3
            p, q = (ax + dx, ay + dy), (ax + 2 * dx, ay + 2 * dy)
            # the new peak sits outside the side: the side's direction turned 60° away from the shape
            peak = (p[0] + dx * 0.5 + dy * H, p[1] + dy * 0.5 - dx * H)
            out += [(ax, ay), p, peak, q]
        pts = out
    return pts


def _stacked_triangles(n: int, c: ColourRole) -> list[tuple[float, float, float, float, ColourRole]]:
    """A triangle of side n (apex up, y down) cut by lines parallel to each side into n² unit triangles."""
    apex, left, right = (n / 2, 0.0), (0.0, n * H), (float(n), n * H)
    lerp = lambda a, b, t: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)  # noqa: E731
    segs = []
    for k in range(n + 1):
        t = k / n
        segs.append((*lerp(apex, left, t), *lerp(apex, right, t), c))  # parallel to the base
        segs.append((*lerp(left, apex, t), *lerp(left, right, t), c))  # parallel to the right side
        segs.append((*lerp(right, apex, t), *lerp(right, left, t), c))  # parallel to the left side
    return [s for s in segs if (s[0], s[1]) != (s[2], s[3])]


def geometry(shape: LibraryShape) -> Geometry:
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
        case HexagonalDots(rings=k, colour=c):
            m = k - 1
            return Geometry(dots=[
                (q + r / 2, r * H, c) for r in range(-m, m + 1) for q in range(-m, m + 1) if abs(q + r) <= m
            ])
        case StackedSquares(n=n, colour=c):
            segs = [(0, float(i), float(n), float(i), c) for i in range(n + 1)]
            segs += [(float(i), 0, float(i), float(n), c) for i in range(n + 1)]
            return Geometry(segments=segs)  # type: ignore[arg-type]
        case StackedTriangles(n=n, colour=c):
            return Geometry(segments=_stacked_triangles(n, c))
        case KochSnowflake(steps=k, colour=c):
            return Geometry(outlines=[(_koch(k), c)])
        case _:
            assert_never(shape)


def to_prims(
    geo: Geometry, x: float, y: float, scale: float, colours: dict[str, str], line_px: float, dot_px: tuple[float, float]
) -> list[Prim]:
    """``geo`` drawn at ``scale`` px per unit, its bounding box's top-left at (x, y). A dot's radius stays within
    ``dot_px`` (min, max): visible on a small screen, never a blob on a big one."""
    x0, y0, _, _ = geo.bbox()
    px = lambda u, v: (x + (u - x0) * scale, y + (v - y0) * scale)  # noqa: E731
    out = [Prim("polygon", colours["ink"], colours[role], line_px, tuple(px(*p) for p in pts)) for pts, role in geo.fills]
    out += [Prim("polygon", colours[role], None, line_px, tuple(px(*p) for p in pts)) for pts, role in geo.outlines]
    out += [Prim("path", colours[role], None, line_px, (px(a, b), px(c, d))) for a, b, c, d, role in geo.segments]
    r = min(max(DOT_R * scale, dot_px[0]), dot_px[1])
    out += [Prim("dot", None, colours[role], 0, centre=px(u, v), r=r, rough=False) for u, v, role in geo.dots]
    return out
