"""The fixed look of every picture: one font, the colour roles, and one size profile per screen.

Nothing a model writes can change these. A scene spec names colour *roles* (``a``, ``highlight``…), never a colour, and
never a size or a font. Changing any number here is a new ``version``, so pictures made under an older theme are known
to be stale.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

THEME_DIR = Path(__file__).parent / "theme"

_HEX = re.compile(r"^#[0-9A-F]{6}$")

TextRole = Literal["title", "label", "small", "caption"]
StrokeRole = Literal["outline", "line"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Font(_Frozen):
    family: str
    regular: str
    bold: str
    licence: str

    def path(self, weight: Literal["regular", "bold"]) -> Path:
        return THEME_DIR / getattr(self, weight)


class Crayon(_Frozen):
    """The hand-drawn look (rough.js) on one target. A small screen gets less wobble and solid fills."""

    roughness: float = Field(ge=0, le=3)
    fill_style: Literal["hachure", "solid", "zigzag", "cross-hatch"]
    hachure_gap: float = Field(gt=0)


class CutoutLook(_Frozen):
    """How a cut-out picture is redrawn: the colours it is painted in, which ink lines go over them, and how much it
    must look like the picture to be used at all."""

    palette: tuple[str, ...] = ()
    """The swatches (#hex) every area is painted in, its nearest one; empty: the theme's own colours. A larger palette
    than the theme's, so a pink shape stays pink and a sky stays pale, but every cut-out still uses one set of colours."""
    outline: bool = False
    """Ink each object's silhouette, at the target's ``outline`` stroke, as every drawn figure is outlined (not an
    outline drawing's: its own printed lines are drawn)."""
    part_lines: float = Field(0.0, ge=0, le=1)
    """Ink the edge of every colour area at least this share of the picture (thin lines; 0: none)."""
    min_overlap: float = Field(0.0, ge=0, le=1)
    """The cut-out must cover at least this share of the picture's objects (intersection over union), else it fails its
    ``likeness`` check and the figure falls back to the textbook crop."""
    max_colour_difference: float = Field(100.0, ge=0)
    """The mean colour difference (CIE76) between the cut-out and the picture may be at most this."""


class Target(_Frozen):
    """One screen a picture is made for. Sizes are in the final image's pixels."""

    width: int = Field(gt=0)
    height: int = Field(gt=0)
    margin: int = Field(ge=0)
    formats: tuple[Literal["svg", "png", "jpeg"], ...]
    text_px: dict[TextRole, float]
    stroke_px: dict[StrokeRole, float]
    min_text_px: float = Field(gt=0)
    """The smallest text's line box, as production measures it. Loose: Kalam's line box is ~1.6x its font size."""
    min_font_px: float = Field(gt=0)
    """The smallest font size allowed: the stricter rule, so text shrunk to fit a screen cannot slip through."""
    min_shape_px: float = Field(gt=0)
    """The smallest a shape drawn on its own scale may be (its longer side): a polygon, a complete graph."""
    min_unit_px: float = Field(gt=0)
    """The smallest one unit of a growing sequence may be: one small square, one dot spacing."""
    min_picture_text_px: float | None = Field(default=None, gt=0)
    """The smallest a textbook crop's own printed words may be once fitted; None: ``min_font_px``. On the web (the
    portal) about three-quarters of their printed size: the size is an estimate that assumes small print, and a reader
    there can enlarge the picture. The device has neither, so it keeps its minimum font."""
    zoom_pages: bool = False
    """A crop whose printed words would be too small is shown zoomed over a few pages (``crop.zoomed_pages``), rather
    than fail: for a small screen. The web shows every figure as one picture (the portal's)."""
    align: int = 1
    """The image's sides are whole multiples of this (the device's hardware JPEG decoder needs 16 px blocks)."""
    jpeg_quality: int | None = None
    crayon: Crayon

    @property
    def picture_text_px(self) -> float:
        return self.min_picture_text_px or self.min_font_px

    @model_validator(mode="after")
    def _consistent(self) -> Target:
        if self.width % self.align or self.height % self.align:
            raise ValueError(f"{self.width}x{self.height} is not whole {self.align} px blocks")
        if set(self.text_px) != set(TextRole.__args__) or set(self.stroke_px) != set(StrokeRole.__args__):
            raise ValueError("every text and stroke role needs a size")
        if min(self.text_px.values()) < max(self.min_text_px, self.min_font_px):
            raise ValueError("a text role is smaller than the target's smallest readable text")
        if ("jpeg" in self.formats) != (self.jpeg_quality is not None):
            raise ValueError("jpeg_quality is set exactly when the target makes a JPEG")
        return self


class Theme(_Frozen):
    version: str
    seed: int
    """Every layout and every rough stroke uses this seed: the same spec always gives the same pixels."""
    font: Font
    colours: dict[str, str]
    targets: dict[Literal["web", "device"], Target]
    cutout: CutoutLook = CutoutLook()

    @field_validator("colours")
    @classmethod
    def _hex(cls, colours: dict[str, str]) -> dict[str, str]:
        bad = [role for role, value in colours.items() if not _HEX.match(value)]
        if bad:
            raise ValueError(f"not an upper-case #RRGGBB colour: {bad}")
        return colours

    @model_validator(mode="after")
    def _fonts_exist(self) -> Theme:
        missing = [p for p in (self.font.regular, self.font.bold, self.font.licence) if not (THEME_DIR / p).is_file()]
        if missing:
            raise ValueError(f"theme files missing: {missing}")
        return self


@cache
def load_theme() -> Theme:
    return Theme.model_validate(json.loads((THEME_DIR / "theme.json").read_text(encoding="utf-8")))
