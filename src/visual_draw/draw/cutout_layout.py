"""Cutout layout: trace the picture (``cutout.py``), turn its colour areas into diagram parts, point each callout at
the part under it, and lay it all out as a diagram, with the objects' outlines as the labels' obstacles."""

from __future__ import annotations

import hashlib
from collections import Counter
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


def _traced(image: str, palette: dict[str, str], colours: int, drop_arrows: bool, swatches: tuple[str, ...] = ()) -> Traced:
    with open(image, "rb") as fh:
        png = fh.read()
    key = hashlib.sha256(png + repr((sorted(palette.items()), colours, drop_arrows, swatches)).encode()).hexdigest()
    if key not in _TRACED:
        if len(_TRACED) >= TRACED_KEEP:
            _TRACED.pop(next(iter(_TRACED)))
        _TRACED[key] = trace(png, palette, colours, drop_arrows, list(swatches))
    return _TRACED[key]


def _area(poly: list[tuple[float, float]]) -> float:
    return abs(cv2.contourArea(np.array(poly, np.float32)))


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


SNAP = 0.04
"""A callout's point off the drawing moves onto the nearest part within this share of the picture's longer side (the
model aimed at a part the tracer drew a little smaller, or at a thin line); farther, it points at nothing."""


def _on_edge(poly: list[tuple[float, float]], x: float, y: float) -> tuple[float, float]:
    """The point of the polygon's outline nearest to (x, y)."""
    pts = np.array(poly, np.float64)
    a, b = pts, np.roll(pts, -1, axis=0)
    ab = b - a
    t = np.clip(((x - a[:, 0]) * ab[:, 0] + (y - a[:, 1]) * ab[:, 1]) / np.maximum((ab**2).sum(axis=1), 1e-9), 0, 1)
    near = a + ab * t[:, None]
    i = int(np.argmin(((near - (x, y)) ** 2).sum(axis=1)))
    return float(near[i, 0]), float(near[i, 1])


def _anchor(parts, x: float, y: float, snap: float) -> tuple[int, tuple[float, float]] | None:
    """The part a callout points at, and its point: on the part as given, else moved onto the nearest part within
    ``snap``; None when no part is that close."""
    i = _part_at(parts, x, y)
    contour = np.array(parts[i][0], np.float32)
    dist = cv2.pointPolygonTest(contour, (x, y), True)
    if dist >= 0:
        return i, (x, y)
    if -dist <= snap:
        return i, _on_edge(parts[i][0], x, y)
    return None


def compile_cutout(fig: Cutout, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    # a picture the textbook labels has its own label arrows, which our callouts replace
    look = theme.cutout
    traced = _traced(fig.image, theme.colours, fig.colours, drop_arrows=bool(fig.callouts), swatches=look.palette)
    if not traced.parts:
        raise ValueError("nothing to cut out of the picture")
    # Built by code from the tracer, so the limits a model is held to (40 parts) do not apply: construct directly.
    parts = tuple(
        Part.model_construct(id=f"p{i}", shape=PolygonPart.model_construct(kind="polygon", points=tuple(poly)),
                             stroke=None, fill=role, weight="normal")
        for i, (poly, role, _) in enumerate(traced.parts)
    )
    callouts, misses = [], []
    snap = SNAP * max(traced.width, traced.height)
    for co in fig.callouts:
        x, y = co.at[0] * traced.width, co.at[1] * traced.height
        found = _anchor(traced.parts, x, y, snap)
        if found is None:
            misses.append(co.text)
            found = (_part_at(traced.parts, x, y), (x, y))
        callouts.append(Callout(text=co.text, part=f"p{found[0]}", at=found[1]))
    # Ink over the fills, as every drawn figure is outlined: the edges of the bigger colour areas (thin), then each
    # object's silhouette (the outline stroke).
    picture = traced.width * traced.height
    # An outline drawing's own printed lines are its outline: no ink of ours goes over it.
    drawn_lines = not traced.line_art
    edges = [poly for poly, _, _ in traced.parts if _area(poly) >= look.part_lines * picture
             and not any(poly is s for s in traced.silhouettes)] if look.part_lines and drawn_lines else []
    outlines = traced.silhouettes if look.outline and drawn_lines else []
    ink = tuple(
        Part.model_construct(id=f"{prefix}{i}", shape=PolygonPart.model_construct(kind="polygon", points=tuple(poly)),
                             stroke="ink", fill=None, weight="thin" if prefix == "e" else "normal")
        for prefix, polys in (("e", edges), ("s", outlines)) for i, poly in enumerate(polys)
    )
    diagram = Diagram.model_construct(kind="diagram", parts=parts + ink, callouts=tuple(callouts))
    start = len(scene.prims)
    compile_diagram(diagram, fr, target, theme, scene, outlines=traced.objects)
    labels = scene.engine
    # The traced areas are the first prims the diagram added, in order: each takes its own swatch, filled
    # solid with exact edges (no crayon wobble or hatching on a traced picture).
    for i, (_, _, hex_colour) in enumerate(traced.parts):
        scene.prims[start + i] = replace(scene.prims[start + i], fill=hex_colour, fill_style="solid", rough=False)
    # The silhouettes take the line stroke, not the heavier outline one: a cut-out's thin parts (a kite's tail) would
    # drown in a thicker line.
    scene.engine = f"cutout ({len(parts)} shapes" + (f", {labels})" if callouts else ")")
    scene.callout_misses = misses if callouts else None
    roles = Counter(role for _, role, _ in traced.parts)
    overlap, colour_difference = traced.likeness
    scene.likeness = (overlap >= look.min_overlap and colour_difference <= look.max_colour_difference,
                      f"covers {overlap:.0%} of the picture's objects, colours {colour_difference:.0f} apart (CIE76)")
    scene.look = {
        "colour": "palette" if look.palette else "theme",  # each area takes its nearest swatch
        "outline": "printed lines" if traced.line_art else "ink" if outlines or edges else "none",
        "outlined": len(outlines),
        "edges": len(edges),
        "shapes": len(parts),
        "exact": ",".join(f"{k}:{n}" for k, n in sorted(traced.kinds.items())),
        "overlap": overlap,
        "colour_difference": colour_difference,
        "roles": ",".join(f"{r}:{n}" for r, n in roles.most_common()),
        "shift": traced.shift,
        "callouts": len(callouts),
    }
