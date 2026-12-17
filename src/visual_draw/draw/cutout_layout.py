"""Cutout layout: trace the picture (``cutout.py``), turn its colour areas into diagram parts, point each callout at
the part under it, and lay it all out as a diagram, with the objects' outlines as the labels' obstacles."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import cv2
import numpy as np

from visual_draw.draw.cutout import Traced, trace
from visual_draw.draw.diagram import compile_diagram
from visual_draw.draw.scene import Frame, Scene
from visual_draw.draw.spec import Callout, Cutout, Diagram, Part, PolygonPart
from visual_draw.theme import Target, Theme


_TRACED: dict[str, Traced] = {}
TRACED_KEEP = 16
"""Traced pictures kept in memory: a figure is traced once and shared by both screens and every draw of it."""


def _traced(image: str, palette: dict[str, str], colours: int) -> Traced:
    with open(image, "rb") as fh:
        png = fh.read()
    key = hashlib.sha256(png + repr((sorted(palette.items()), colours)).encode()).hexdigest()
    if key not in _TRACED:
        if len(_TRACED) >= TRACED_KEEP:
            _TRACED.pop(next(iter(_TRACED)))
        _TRACED[key] = trace(png, palette, colours)
    return _TRACED[key]


def _part_at(parts: list[tuple[list[tuple[float, float]], str, str]], x: float, y: float) -> int:
    """The smallest part containing the point, else the nearest one."""
    best, best_key = 0, (1, float("inf"))
    for i, (poly, _, _) in enumerate(parts):
        contour = np.array(poly, np.float32)
        dist = cv2.pointPolygonTest(contour, (x, y), True)
        key = (0, cv2.contourArea(contour)) if dist >= 0 else (1, -dist)
        if key < best_key:
            best, best_key = i, key
    return best


def compile_cutout(fig: Cutout, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    traced = _traced(fig.image, theme.colours, fig.colours)
    if not traced.parts:
        raise ValueError("nothing to cut out of the picture")
    # Built by code from the tracer, so the limits a model is held to (40 parts) do not apply: construct directly.
    parts = tuple(
        Part.model_construct(id=f"p{i}", shape=PolygonPart.model_construct(kind="polygon", points=tuple(poly)),
                             stroke=None, fill=role, weight="normal")
        for i, (poly, role, _) in enumerate(traced.parts)
    )
    callouts = []
    for co in fig.callouts:
        x, y = co.at[0] * traced.width, co.at[1] * traced.height
        callouts.append(Callout(text=co.text, part=f"p{_part_at(traced.parts, x, y)}", at=(x, y)))
    diagram = Diagram.model_construct(kind="diagram", parts=parts, callouts=tuple(callouts))
    start = len(scene.prims)
    compile_diagram(diagram, fr, target, theme, scene, outlines=traced.objects)
    labels = scene.engine
    # The traced areas are the first prims the diagram added, in order: each takes its own repainted colour, filled
    # solid with exact edges (no crayon wobble or hatching on a traced picture).
    for i, (_, _, hex_colour) in enumerate(traced.parts):
        scene.prims[start + i] = replace(scene.prims[start + i], fill=hex_colour, fill_style="solid", rough=False)
    scene.engine = f"cutout ({len(parts)} shapes" + (f", {labels})" if callouts else ")")
