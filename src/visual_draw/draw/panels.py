"""Panels layout: several figures printed together, one band each from top to bottom, with the panel's label in a
column on the left. Each band is laid out by its own kind's engine, inside the band.
"""

from __future__ import annotations

from collections.abc import Callable

from visual_draw.draw.measure import measure
from visual_draw.draw.scene import Box, Frame, PlacedText, Prim, Scene
from visual_draw.draw.spec import Panels
from visual_draw.theme import Target, Theme


def compile_panels(fig: Panels, fr: Frame, target: Target, theme: Theme, scene: Scene, compile_one: Callable) -> None:
    area, gap = fr.area, fr.gap
    labels = [measure(p.label, target.text_px["small"]) if p.label else None for p in fig.panels]
    col = max((lb.width for lb in labels if lb), default=0)
    col = col + gap if col else 0
    n = len(fig.panels)
    band_h = (area.h - gap * (n - 1)) / n
    for i, (panel, lb) in enumerate(zip(fig.panels, labels, strict=True)):
        top = area.y + i * (band_h + gap)
        if i:
            y = top - gap / 2
            scene.prims.append(Prim("path", theme.colours["dim"], None, target.stroke_px["line"] * 0.5,
                                    ((area.x, y), (area.right, y))))
        if lb:
            scene.texts.append(PlacedText(Box(area.x, top + (band_h - lb.height) / 2, lb.width, lb.height), lb, "label"))
        compile_one(panel.figure, Frame(Box(area.x + col, top, area.w - col, band_h), [], gap), target, theme, scene)
    scene.engine, scene.rows = f"panels ({n})", n
