"""Text measured with HarfBuzz and the theme's own font file, so layout knows each label's exact size before placing it.

The renderer (resvg) draws with the same file, so what is measured is what is drawn.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Literal

import uharfbuzz as hb

from visual_draw.theme import load_theme

Weight = Literal["regular", "bold"]


@dataclass(frozen=True)
class TextBox:
    text: str
    size_px: float
    weight: Weight
    width: float
    height: float
    """The font's line box (ascender to descender) at this size: what a browser reports as the text's height."""
    ascent: float
    """Baseline offset from the box's top."""


@cache
def _font(weight: Weight) -> tuple[hb.Font, int, int, int]:
    blob = hb.Blob.from_file_path(str(load_theme().font.path(weight)))
    face = hb.Face(blob)
    font = hb.Font(face)
    extents = font.get_font_extents("ltr")
    return font, face.upem, extents.ascender, extents.descender


def measure(text: str, size_px: float, weight: Weight = "regular") -> TextBox:
    font, upem, ascender, descender = _font(weight)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    scale = size_px / upem
    width = sum(p.x_advance for p in buf.glyph_positions) * scale
    return TextBox(text, size_px, weight, width, (ascender - descender) * scale, ascender * scale)
