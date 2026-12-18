"""Picture cards layout: each card's picture cut out of the figure (``pieces.place_picture``: inked like a cutout when it
cuts cleanly, else as printed) inside a tinted card, with its printed label under it in the theme's font.

The grid is chosen per screen: the number of columns that gives the smallest picture the most room, cards in reading
order. Every label takes one size, the largest at which the longest one fits its card. A grid whose pictures would be
too small to make out, or whose labels would be too small to read, does not fit, and the figure falls back.
"""

from __future__ import annotations

import math

from visual_draw.draw.measure import measure
from visual_draw.draw.pieces import aspect, cut_region, place_picture, sizes
from visual_draw.draw.scene import Box, Frame, PlacedText, Prim, Scene, light
from visual_draw.draw.sequence import DoesNotFit
from visual_draw.draw.spec import Cards
from visual_draw.theme import Target, Theme

ROLES = ("a", "b", "c", "d")
"""The cards' tints, in turn."""


def _label_size(labels: list[str], width: float, target: Target) -> float | None:
    for size in sizes(target, target.text_px["label"]):
        if all(measure(t, size).width <= width for t in labels):
            return size
    return None


def _grid(n: int, aspects: list[float], area: Box, gap: float, label_h: float, pad: float):
    """(columns, cell width, cell height, picture box size) giving the smallest picture the most room."""
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        cell_w = (area.w - gap * (cols - 1)) / cols
        cell_h = (area.h - gap * (rows - 1)) / rows
        pic_w, pic_h = cell_w - 2 * pad, cell_h - 2 * pad - label_h
        if pic_w <= 0 or pic_h <= 0:
            continue
        smallest = min(max(min(pic_w, pic_h * a), min(pic_h, pic_w / a)) for a in aspects)  # the longer side, fitted
        if best is None or smallest > best[0]:
            best = (smallest, cols, cell_w, cell_h, pic_w, pic_h)
    return best


def compile_cards(fig: Cards, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    area, gap = fr.area, fr.gap
    pad = gap * 0.5
    paths = [cut_region(fig.image, card.picture) for card in fig.cards]
    aspects = [aspect(p) for p in paths]
    labels = [card.label for card in fig.cards if card.label]
    size, label_h = None, 0.0
    if labels:
        widest_cell = area.w - 2 * pad
        size = _label_size(labels, widest_cell, target)
        if size is None:
            raise DoesNotFit("a card's label cannot be set at a readable size on this screen")
        label_h = measure(labels[0], size).height + pad
    laid = _grid(len(fig.cards), aspects, area, gap, label_h, pad)
    if laid is None:
        raise DoesNotFit("the cards do not fit this screen")
    smallest, cols, cell_w, cell_h, pic_w, pic_h = laid
    if labels:  # one size for every label: the largest at which the longest fits a card
        size = _label_size(labels, cell_w - 2 * pad, target)
        if size is None:
            raise DoesNotFit("a card's label cannot be set at a readable size on this screen")
    rows = math.ceil(len(fig.cards) / cols)
    top = area.y + (area.h - (rows * cell_h + gap * (rows - 1))) / 2
    cut = 0
    for i, (card, path) in enumerate(zip(fig.cards, paths, strict=True)):
        r, k = divmod(i, cols)
        in_row = min(cols, len(fig.cards) - r * cols)
        left = area.x + (area.w - (in_row * cell_w + gap * (in_row - 1))) / 2  # a short last row is centred
        cell = Box(left + k * (cell_w + gap), top + r * (cell_h + gap), cell_w, cell_h)
        colour = theme.colours[ROLES[i % len(ROLES)]]
        scene.prims.append(Prim("rect", colour, light(colour, 0.88), target.stroke_px["line"], rect=cell))
        scene.blocks.append((card.label or f"card {i + 1}", cell))
        picture = Box(cell.x + pad, cell.y + pad, pic_w, pic_h)
        cut += place_picture(path, picture, target, theme, scene, gap) == "cutout"
        if card.label and size is not None:
            lb = measure(card.label, size)
            scene.texts.append(PlacedText(Box(cell.centre[0] - lb.width / 2, cell.bottom - pad - lb.height,
                                              lb.width, lb.height), lb, "label"))
    scene.smallest_shape_px = smallest
    scene.engine = f"cards ({len(fig.cards)} in {cols} columns, {cut} cut out)"
    scene.look = {"colour": "repainted" if cut else "as printed", "outline": "ink" if cut else "none",
                  "cards": len(fig.cards), "cut_out": cut, "as_printed": len(fig.cards) - cut}
