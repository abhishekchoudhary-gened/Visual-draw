"""Mind map layout: a centre (printed words in a box, or the figure's own picture cut out of it) joined by lines to boxes
of words around it.

Arrangements are tried in turn (``ARRANGEMENTS``), each at the largest font it allows: the boxes around the centre on an
ellipse, clockwise from the top, as a mind map is printed; in a column either side of it; then, for a screen too small
for either, the centre on top of (or beside) the boxes in a grid, without lines. A map whose words cannot be set readably either way does not fit, and the figure falls back.
"""

from __future__ import annotations

import math

from visual_draw.draw.pieces import cut_region, edge_point, place_picture, sizes, words_height
from visual_draw.draw.scene import Box, Frame, Prim, Scene, boxes_overlap, light, wrap
from visual_draw.draw.sequence import DoesNotFit
from visual_draw.draw.spec import MindMap
from visual_draw.draw.words import place_words
from visual_draw.theme import Target, Theme

RING_BRANCH_SHARE = 0.3
"""How wide a branch box around the centre may be, as a share of the area (in a grid, a box takes its column)."""
CENTRE_SHARE = 0.36
"""How much of the area's width and height a picture at the centre may take, around a ring."""


def _lines(text: str, size: float, max_w: float, weight="regular"):
    """The text wrapped at exactly ``size``; None when one word is wider than ``max_w``."""
    lines = wrap(text, size, max_w, weight)
    return None if any(ln.width > max_w for ln in lines) else [lines]


def _boxes(fig: MindMap, size: float, max_w: float, pad: float):
    """Each branch's lines at ``size`` wrapped to ``max_w``, and its box size; None when one does not fit that width."""
    out = []
    for text in fig.branches:
        lines = _lines(text, size, max_w - 2 * pad)
        if lines is None:
            return None
        out.append((lines, max(ln.width for ln in lines[0]) + 2 * pad, words_height(lines) + 2 * pad))
    return out


def _centre_box(fig: MindMap, area: Box, size: float, pad: float, share: float):
    """The centre's size and, for words, its lines (bold); (None, 0, 0) when its words do not fit."""
    if fig.picture is not None:
        return None, area.w * share, area.h * share
    lines = _lines(fig.centre or "", size, area.w * 0.3 - 2 * pad, "bold")
    if lines is None:
        return None, 0, 0
    return lines, max(ln.width for ln in lines[0]) + 2 * pad, words_height(lines) + 2 * pad


def _clear(boxes: list[Box], area: Box, gap: float) -> bool:
    inside = all(b.x >= area.x - 0.5 and b.y >= area.y - 0.5 and b.right <= area.right + 0.5
                 and b.bottom <= area.bottom + 0.5 for b in boxes)
    return inside and not any(boxes_overlap(a, b, -gap) for i, a in enumerate(boxes) for b in boxes[i + 1:])


def _ring(fig, area: Box, size: float, pad: float, gap: float, target: Target):
    branches = _boxes(fig, size, area.w * RING_BRANCH_SHARE, pad)
    lines, cw, ch = _centre_box(fig, area, size, pad, CENTRE_SHARE)
    if branches is None or not cw:
        return None
    cx, cy = area.centre
    centre = Box(cx - cw / 2, cy - ch / 2, cw, ch)
    placed = []
    n = len(branches)
    for i, (_, w, h) in enumerate(branches):
        angle = -math.pi / 2 + 2 * math.pi * i / n
        rx, ry = (area.w - w) / 2, (area.h - h) / 2
        bx, by = cx + rx * math.cos(angle), cy + ry * math.sin(angle)
        placed.append(Box(bx - w / 2, by - h / 2, w, h))
    return (centre, lines, placed, branches) if _clear([centre, *placed], area, gap) else None


def _column(boxes: list[tuple[float, float]], x0: float, col_w: float, area: Box, gap: float) -> list[Box] | None:
    """Boxes (width, height) stacked top to bottom in a column, spread evenly down the area, each centred in it."""
    total = sum(h for _, h in boxes)
    if total + gap * (len(boxes) - 1) > area.h:
        return None
    space = (area.h - total) / len(boxes)
    out, y = [], area.y + space / 2
    for w, h in boxes:
        out.append(Box(x0 + (col_w - w) / 2, y, w, h))
        y += h + space
    return out


def _sides(fig, area: Box, size: float, pad: float, gap: float, target: Target):
    """The centre in the middle; the first half of the boxes down the right, the rest up the left (still clockwise)."""
    n = len(fig.branches)
    lines, cw, ch = _centre_box(fig, area, size, pad, CENTRE_SHARE * 0.8)
    if not cw:
        return None
    col_w = (area.w - cw - 4 * gap) / 2
    branches = _boxes(fig, size, col_w, pad)
    if branches is None:
        return None
    right_n = math.ceil(n / 2)
    right = _column([(w, h) for _, w, h in branches[:right_n]], area.right - col_w, col_w, area, gap)
    left = _column([(w, h) for _, w, h in branches[right_n:]][::-1], area.x, col_w, area, gap)
    if right is None or left is None:
        return None
    if fig.picture is not None:
        ch = min(area.h * 0.6, cw * 1.1)
    centre = Box(area.centre[0] - cw / 2, area.centre[1] - ch / 2, cw, ch)
    placed = right + left[::-1]
    return (centre, lines, placed, branches) if _clear([centre, *placed], area, gap) else None


def _grid(fig, area: Box, size: float, pad: float, gap: float, target: Target, beside: bool = False):
    """The centre on top (or to the left, ``beside``) and the boxes in a grid under it (or beside it), in order."""
    n = len(fig.branches)
    lines, cw, ch = _centre_box(fig, area, size, pad, 1.0)
    if not cw:
        return None
    if beside:
        cw = area.w * 0.25 if fig.picture is not None else cw
        ch = min(area.h, cw * 1.3) if fig.picture is not None else ch
        room = Box(area.x + cw + gap * 1.5, area.y, area.w - cw - gap * 1.5, area.h)
    for cols in range(min(n, 4), 0, -1):
        width = room.w if beside else area.w
        cell_w = (width - gap * (cols - 1)) / cols
        branches = _boxes(fig, size, cell_w, pad)
        if branches is None:
            continue
        rows = math.ceil(n / cols)
        row_h = [max(h for _, _, h in branches[r * cols:(r + 1) * cols]) for r in range(rows)]
        boxes_h = sum(row_h) + gap * (rows - 1)
        if beside:
            centre = Box(area.x, area.centre[1] - ch / 2, cw, ch)
            left, y = room.x, area.y + (area.h - boxes_h) / 2
        else:
            if fig.picture is not None:
                ch = area.h - boxes_h - gap * 1.5
                cw = min(area.w * 0.5, ch * 1.4)
            centre = Box(area.centre[0] - cw / 2, area.y, cw, ch)
            left, y = area.x, area.y + ch + gap * 1.5
        if ch < target.min_shape_px:
            continue
        placed = []
        for r in range(rows):
            for k, (_, w, h) in enumerate(branches[r * cols:(r + 1) * cols]):
                placed.append(Box(left + k * (cell_w + gap) + (cell_w - w) / 2, y, w, h))
            y += row_h[r] + gap
        if _clear([centre, *placed], area, gap / 2):
            return centre, lines, placed, branches
    return None


ARRANGEMENTS = (
    ("ring", _ring, True),
    ("sides", _sides, True),
    ("grid", _grid, False),
    ("beside", lambda *a: _grid(*a, beside=True), False),
)
"""Tried in order, each from the largest font down; the third says whether lines join the centre to its boxes (in a
grid they would run through the boxes in between)."""


def _arrange(fig: MindMap, area: Box, pad: float, gap: float, target: Target):
    """The first arrangement that fits, at the largest font it allows: (its name, whether lines join, the layout)."""
    for name, layout, joined in ARRANGEMENTS:
        for size in sizes(target, target.text_px["label"]):
            if (laid := layout(fig, area, size, pad, gap, target)) is not None:
                return name, joined, laid
    raise DoesNotFit("the mind map's words cannot be set at a readable size on this screen")


def compile_mind_map(fig: MindMap, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    area, gap = fr.area, fr.gap
    pad = gap * 0.8
    arrangement, joined, laid = _arrange(fig, area, pad, gap, target)
    centre, centre_lines, placed, branches = laid
    c, line_w = theme.colours, target.stroke_px["line"]
    colour = c[fig.colour]
    for box in placed if joined else ():  # lines first: the boxes' fills sit over their ends
        scene.prims.append(Prim("path", c["dim"], None, line_w,
                                (edge_point(centre, box.centre), edge_point(box, centre.centre))))
    if fig.picture is not None:
        how = place_picture(cut_region(fig.image, fig.picture), centre, target, theme, scene, gap)
        scene.smallest_shape_px = max(centre.w, centre.h)
    else:
        how = "words"
        scene.prims.append(Prim("rect", colour, light(colour), target.stroke_px["outline"], rect=centre))
        place_words(centre_lines, centre, pad, scene, centred=True)
    scene.blocks.append(("centre", centre))
    for i, (box, (lines, _, _)) in enumerate(zip(placed, branches, strict=True)):
        scene.prims.append(Prim("rect", colour, light(colour, 0.9), line_w, rect=box))
        scene.blocks.append((f"branch {i + 1}", box))
        place_words(lines, box, pad, scene)
    size = branches[0][0][0][0].size_px
    scene.engine = f"mind map ({arrangement}, {len(placed)} boxes at {size:.0f} px, centre {how})"
    if how in ("cutout", "crop"):
        scene.look = {"colour": "repainted" if how == "cutout" else "as printed",
                      "outline": "ink" if how == "cutout" else "none", "centre": how}
