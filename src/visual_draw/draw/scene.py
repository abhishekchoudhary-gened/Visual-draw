"""The scene: a laid-out figure on one target, in that target's pixels. Every kind compiles to this, and one renderer
and one set of checks read it.

- ``prims``: what is drawn (polygons, open paths, curves, circles, rects, dots), with colours already resolved.
- ``texts``: every string, with its measured box.
- ``blocks``: the boxes of separate things that must not overlap each other (a sequence's items, a structure's nodes).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Literal

from visual_draw.draw.measure import TextBox, measure
from visual_draw.theme import Target

Point = tuple[float, float]


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def centre(self) -> Point:
        return self.x + self.w / 2, self.y + self.h / 2


@dataclass(frozen=True)
class PlacedText:
    box: Box
    text: TextBox
    role: str
    """title, caption, label or node."""


@dataclass(frozen=True)
class Prim:
    kind: Literal["polygon", "path", "curve", "circle", "rect", "dot", "image"]
    stroke: str | None
    fill: str | None
    width: float
    points: tuple[Point, ...] = ()
    centre: Point = (0, 0)
    r: float = 0
    rect: Box | None = None
    rough: bool = True
    """False for what must stay exact: dots and arrowheads."""
    href: str = ""
    """An image's PNG, base64 (kind ``image``)."""
    fill_style: str | None = None
    """Overrides the target's crayon fill: a traced cutout is filled solid, so it does not wash out."""


@dataclass
class Scene:
    width: int
    height: int
    prims: list[Prim] = field(default_factory=list)
    texts: list[PlacedText] = field(default_factory=list)
    blocks: list[tuple[str, Box]] = field(default_factory=list)
    leaders: list[tuple[int, Point, Point]] = field(default_factory=list)
    """Callout arrows: (index of their label in ``texts``, start, tip)."""
    engine: str = ""
    rows: int = 0
    solver_ms: float = 0
    smallest_shape_px: float | None = None
    """The smallest shape drawn on its own scale (its longer side)."""
    smallest_unit_px: float | None = None
    """The smallest unit of a growing sequence (one square, one dot spacing)."""
    picture_text_px: float | None = None
    """For a textbook crop with printed text in it: about how tall that text is once fitted."""
    callout_misses: list[str] | None = None
    likeness: tuple[bool, str] | None = None
    """For a cutout: does it look enough like the picture (the theme's ``cutout`` limits), and how much it does."""
    """For a cutout with callouts: the labels whose point is on no traced part, even after moving it to the nearest."""
    look: dict[str, str | int | float] | None = None
    """What the figure's colour and outline came to, in closed names and numbers (``colour``, ``outline`` and, for a
    cutout, its shapes, colour roles and repaint shift); None for a drawn figure, which is all theme colours and crayon."""


@dataclass(frozen=True)
class Frame:
    """The area left for the figure once the title (top) and caption (bottom) are placed."""

    area: Box
    texts: list[PlacedText]
    gap: float


def wrap(text: str, size: float, max_w: float, weight: Literal["regular", "bold"] = "regular") -> list[TextBox]:
    """Words filled into lines no wider than ``max_w``. A line breaks at a space, or after a slash inside a word
    ("sweet/sour/salty" as printed, with no space added), so a list of choices can wrap."""
    lines: list[str] = []
    for word in text.split():
        for n, piece in enumerate(re.split(r"(?<=/)(?=.)", word)):
            trial = (lines[-1] + ("" if n else " ") + piece) if lines else piece
            if lines and measure(trial, size, weight).width <= max_w:
                lines[-1] = trial
            else:
                lines.append(piece)
    return [measure(line, size, weight) for line in lines]


def frame(title: str, caption: str | None, target: Target) -> Frame:
    W, H, m, t = target.width, target.height, target.margin, target.text_px
    gap = max(t["small"] * 0.6, 4)
    texts, y = [], m
    for line in wrap(title, t["title"], W - 2 * m, "bold"):
        texts.append(PlacedText(Box((W - line.width) / 2, y, line.width, line.height), line, "title"))
        y += line.height
    top, bottom = y + gap, H - m
    if caption:
        for line in reversed(wrap(caption, t["caption"], W - 2 * m)):
            bottom -= line.height
            texts.append(PlacedText(Box((W - line.width) / 2, bottom, line.width, line.height), line, "caption"))
        bottom -= gap
    return Frame(Box(m, top, W - 2 * m, bottom - top), texts, gap)


def arrowhead(start: Point, tip: Point, size: float, colour: str) -> Prim:
    """A filled triangle at ``tip``, pointing away from ``start``."""
    angle = math.atan2(tip[1] - start[1], tip[0] - start[0])
    left = (tip[0] - size * math.cos(angle - 0.45), tip[1] - size * math.sin(angle - 0.45))
    right = (tip[0] - size * math.cos(angle + 0.45), tip[1] - size * math.sin(angle + 0.45))
    return Prim("polygon", colour, colour, 1, (tip, left, right), rough=False)


def segment_hits_box(p: Point, q: Point, box: Box) -> bool:
    """Liang–Barsky clipping: does the segment p→q pass through the box?"""
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for edge_p, edge_q in ((-dx, p[0] - box.x), (dx, box.right - p[0]), (-dy, p[1] - box.y), (dy, box.bottom - p[1])):
        if edge_p == 0:
            if edge_q < 0:
                return False
        else:
            t = edge_q / edge_p
            if edge_p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def boxes_overlap(a: Box, b: Box, tolerance: float = 0.5) -> bool:
    return min(a.right, b.right) - max(a.x, b.x) > tolerance and min(a.bottom, b.bottom) - max(a.y, b.y) > tolerance


def light(hex_colour: str, amount: float = 0.78) -> str:
    """The colour mixed with white: a pale fill that text stays readable on."""
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: round(c + (255 - c) * amount)  # noqa: E731
    return f"#{mix(r):02X}{mix(g):02X}{mix(b):02X}"
