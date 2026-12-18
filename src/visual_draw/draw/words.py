"""Text box layout: printed sentences set again in the theme's font, in a tinted box, at the largest size that fits the
screen (from the label size down to the screen's minimum). Short text gets a box only as wide as its longest line.
A text that does not fit even at the minimum size does not fit (the route fails, and the figure falls back).
"""

from __future__ import annotations

from visual_draw.draw.pieces import fit_words, must_fit, words_height
from visual_draw.draw.scene import Box, Frame, PlacedText, Prim, Scene, light
from visual_draw.draw.spec import TextBlock
from visual_draw.theme import Target, Theme

LARGEST = 1.25
"""A box's words start this much bigger than a label, and shrink until they fit."""


def place_words(blocks, box: Box, pad: float, scene: Scene, role: str = "label", centred: bool = False) -> None:
    """Stack the lines inside ``box`` from its top (``pad`` in), each paragraph after a small gap."""
    y = box.y + pad
    for n, lines in enumerate(blocks):
        if n and lines:
            y += lines[0].height * 0.4
        for line in lines:
            x = box.x + (box.w - line.width) / 2 if centred else box.x + pad
            scene.texts.append(PlacedText(Box(x, y, line.width, line.height), line, role))
            y += line.height


def compile_text_box(fig: TextBlock, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    area, pad = fr.area, fr.gap * 1.2
    blocks = must_fit(
        fit_words(list(fig.paragraphs), area.w - 2 * pad, area.h - 2 * pad, target, target.text_px["label"] * LARGEST,
                  fig.heading),
        "the box's words",
    )
    width = max(line.width for lines in blocks for line in lines) + 2 * pad
    height = words_height(blocks) + 2 * pad
    box = Box(area.x + (area.w - width) / 2, area.y + (area.h - height) / 2, width, height)
    colour = theme.colours[fig.colour]
    scene.prims.append(Prim("rect", colour, light(colour), target.stroke_px["line"], rect=box))
    scene.blocks.append(("text box", box))
    place_words(blocks, box, pad, scene)
    scene.engine = f"text box ({sum(len(lines) for lines in blocks)} lines at {blocks[-1][-1].size_px:.0f} px)"
