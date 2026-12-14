"""Sequence layout: items in reading order, each a library shape with its label under it. Plain code, no solver.

Stage 1 showed a constraint solver adds nothing here: the discrete choice (how many rows) and the largest scale that
fits are computed exactly, and a grid places everything.
"""

from __future__ import annotations

from visual_draw.draw.measure import measure
from visual_draw.draw.scene import Box, Frame, PlacedText, Scene
from visual_draw.draw.shapes import geometry, to_prims
from visual_draw.draw.spec import Sequence
from visual_draw.theme import Target, Theme

ROW_KEEP = 0.7
"""A row is split only when that draws the items more than 1/0.7 ≈ 1.4 times bigger."""


class DoesNotFit(ValueError):
    pass


def _rows(n: int, r: int) -> list[range]:
    """n items in r rows, in reading order, the earlier rows never shorter."""
    per, extra = divmod(n, r)
    out, start = [], 0
    for i in range(r):
        k = per + (1 if i < extra else 0)
        out.append(range(start, start + k))
        start += k
    return out


def _fit(sizes, labels, rows, area: Box, gap_x, gap_y, gap_label) -> float:
    """The largest scale (px per unit) at which ``rows`` fit the area, or 0."""

    def fits(s: float) -> bool:
        total_h = 0.0
        for row in rows:
            width = sum(max(sizes[i][0] * s, labels[i].width if labels[i] else 0) for i in row) + gap_x * (len(row) - 1)
            if width > area.w:
                return False
            lab = max((labels[i].height + gap_label for i in row if labels[i]), default=0)
            total_h += max(sizes[i][1] * s for i in row) + lab
        return total_h + gap_y * (len(rows) - 1) <= area.h

    lo, hi = 0.0, max(area.w, area.h)
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid)
    return lo


def compile_sequence(fig: Sequence, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    area, gap = fr.area, fr.gap
    geos = [geometry(item.shape) for item in fig.items]
    sizes = [g.size() for g in geos]
    if not fig.same_scale:
        sizes = [(w / max(w, h), h / max(w, h)) for w, h in sizes]
    labels = [measure(it.label, target.text_px["label"]) if it.label else None for it in fig.items]
    gap_x, gap_y, gap_label = gap * 1.5, gap, gap * 0.5

    n = len(fig.items)
    fits = [_fit(sizes, labels, _rows(n, r), area, gap_x, gap_y, gap_label) for r in range(1, n + 1)]
    r = next(r for r in range(1, n + 1) if fits[r - 1] >= ROW_KEEP * max(fits))
    scale, rows = fits[r - 1], _rows(n, r)
    if scale <= 0:
        raise DoesNotFit("the items and their labels do not fit this screen at any size")

    item_w = [sizes[i][0] * scale for i in range(n)]
    item_h = [sizes[i][1] * scale for i in range(n)]
    lab_h = [labels[i].height + gap_label if labels[i] else 0 for i in range(n)]
    used_h = sum(max(item_h[i] for i in row) + max(lab_h[i] for i in row) for row in rows) + gap_y * (len(rows) - 1)
    line = target.stroke_px["line"]
    dot = (line, target.text_px["label"] * 0.3)
    y = area.y + (area.h - used_h) / 2
    for row in rows:
        cells = [max(item_w[i], labels[i].width if labels[i] else 0) for i in row]
        x = area.x + (area.w - sum(cells) - gap_x * (len(row) - 1)) / 2
        base = y + max(item_h[i] for i in row)
        for i, cell in zip(row, cells, strict=True):
            box = Box(x + (cell - item_w[i]) / 2, base - item_h[i], item_w[i], item_h[i])
            gw, gh = geos[i].size()
            unit = min(box.w / gw, box.h / gh)
            scene.prims += to_prims(geos[i], box.x, box.y, unit, theme.colours, line, dot)
            scene.blocks.append((f"item {i + 1}", box))
            g = geos[i]
            if fig.same_scale:
                if len(g.dots) + len(g.segments) + len(g.fills) + len(g.outlines) > 1:  # a lone dot has no unit
                    scene.smallest_unit_px = min(unit, scene.smallest_unit_px or unit)
            else:
                side = max(box.w, box.h)
                scene.smallest_shape_px = min(side, scene.smallest_shape_px or side)
            if labels[i]:
                lb = labels[i]
                scene.texts.append(PlacedText(Box(x + (cell - lb.width) / 2, base + gap_label, lb.width, lb.height), lb, "label"))
            x += cell + gap_x
        y = base + max(lab_h[i] for i in row) + gap_y
    scene.engine, scene.rows = "grid", len(rows)
