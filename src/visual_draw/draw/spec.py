"""The Stage 1 scene spec: what a figure shows, never where or how big.

Deliberately small: a figure is a title, an optional caption, and a row of items, each one shape with a label under it.
It covers the five spike figures; Stage 2 replaces it with the general schema. A spec names colour *roles*, never a
colour, and has no sizes, positions or fonts.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ColourRole = Literal["ink", "dim", "a", "b", "c", "d", "highlight", "good", "bad"]


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Polygon(_Spec):
    kind: Literal["polygon"] = "polygon"
    sides: int = Field(ge=3, le=12)
    colour: ColourRole


class CompleteGraph(_Spec):
    """``n`` points, every pair joined by a line."""

    kind: Literal["complete_graph"] = "complete_graph"
    n: int = Field(ge=2, le=8)
    colour: ColourRole = "bad"
    """The points' colour; the lines are ink."""


class TriangularDots(_Spec):
    """Dots stacked in a triangle: 1 on top, ``rows`` at the bottom."""

    kind: Literal["triangular_dots"] = "triangular_dots"
    rows: int = Field(ge=1, le=10)
    colour: ColourRole


class OddSquare(_Spec):
    """An ``n``×``n`` square of dots, split by L-shaped lines into 1, 3, 5… dots."""

    kind: Literal["odd_square"] = "odd_square"
    n: int = Field(ge=1, le=10)
    colour: ColourRole = "ink"
    lines: ColourRole = "bad"


class Hypercube(_Spec):
    """A point (0), segment (1), square (2), cube (3) or 4-D cube (4), each made of two copies of the one before."""

    kind: Literal["hypercube"] = "hypercube"
    dim: int = Field(ge=0, le=4)
    colour: ColourRole = "ink"
    copy_colour: ColourRole = "b"
    """The second copy's colour."""


Shape = Annotated[Polygon | CompleteGraph | TriangularDots | OddSquare | Hypercube, Field(discriminator="kind")]


class Item(_Spec):
    shape: Shape
    label: str | None = Field(default=None, max_length=40)


class Source(_Spec):
    """Where the textbook prints the figure: a PDF page (1-based) and the figure's box as fractions of the page."""

    book: str
    pdf_page: int = Field(ge=1)
    crop: tuple[float, float, float, float]
    """left, top, right, bottom, each 0–1."""


class FigureSpec(_Spec):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str = Field(max_length=60)
    caption: str | None = Field(default=None, max_length=90)
    items: tuple[Item, ...] = Field(min_length=1, max_length=12)
    same_scale: bool = True
    """Items drawn at one common scale, so a bigger shape looks bigger (a growing sequence). False: each fills its slot."""
    source: Source
