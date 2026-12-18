"""Scene spec v1: what a figure shows, never where it goes on a screen, how big it is or which font or colour it uses.

A figure is one of these kinds, each laid out by its own engine:

- ``sequence``: items in reading order, each a shape from the library with a label under it (code layout).
- ``structure``: boxes joined by arrows, such as a flowchart or a tree (ELK layout).
- ``diagram``: a drawing made of parts, with labels pointing at them (the parts are drawn as given, Penrose places the
  labels).
- ``panels``: several of the above printed together, one band each.
- ``text_box``: printed sentences in a box (a note, an information box), set again in the theme's font.
- ``mind_map``: a centre (printed words, or the figure's own picture cut out) with boxes of words around it.
- ``cards``: picture cards in reading order, each picture cut out of the figure, with its printed label under it.
- ``cutout``: a textbook illustration cut out, repainted in the theme's colours and traced, with our own callouts.
- ``crop``: the textbook's own picture, fitted to the screen (never chosen by a model's spec, set by code).

A spec names colour *roles* (``a``, ``highlight``…), never a colour. A diagram's part geometry is in its own abstract
units (the shape of a kite is content); where it lands on a screen and how big, and where every label goes, are
decided by layout. Unknown fields are refused, so a spec cannot sneak in a position or a size.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, Json, model_validator

SPEC_VERSION = "scene-spec/1"

ColourRole = Literal["ink", "dim", "a", "b", "c", "d", "highlight", "good", "bad", "skin", "paper"]
Point = tuple[float, float]


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------- the sequence kind: a shape library of mathematical structures ----------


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


class HexagonalDots(_Spec):
    """Centred hexagonal dots: one dot, then ``rings`` - 1 hexagonal rings around it (1, 7, 19, 37…)."""

    kind: Literal["hexagonal_dots"] = "hexagonal_dots"
    rings: int = Field(ge=1, le=6)
    colour: ColourRole


class StackedSquares(_Spec):
    """An ``n``×``n`` square made of unit squares (1, 4, 9, 16… small squares)."""

    kind: Literal["stacked_squares"] = "stacked_squares"
    n: int = Field(ge=1, le=8)
    colour: ColourRole = "ink"


class StackedTriangles(_Spec):
    """A triangle of side ``n`` made of unit triangles (1, 4, 9, 16… small triangles)."""

    kind: Literal["stacked_triangles"] = "stacked_triangles"
    n: int = Field(ge=1, le=8)
    colour: ColourRole = "ink"


class KochSnowflake(_Spec):
    """The Koch snowflake after ``steps`` steps: 0 is a triangle, each step replaces every side's middle third with two
    sides of a smaller triangle pointing out."""

    kind: Literal["koch_snowflake"] = "koch_snowflake"
    steps: int = Field(ge=0, le=4)
    colour: ColourRole = "ink"


LibraryShape = Annotated[
    Polygon | CompleteGraph | TriangularDots | OddSquare | Hypercube | HexagonalDots | StackedSquares
    | StackedTriangles | KochSnowflake,
    Field(discriminator="kind"),
]


class Item(_Spec):
    shape: LibraryShape
    label: str | None = Field(default=None, max_length=40)


class Sequence(_Spec):
    kind: Literal["sequence"] = "sequence"
    items: tuple[Item, ...] = Field(min_length=1, max_length=12)
    same_scale: bool = True
    """One common scale, so a bigger shape looks bigger (a growing sequence). False: each fills its slot."""


# ---------- the structure kind: boxes and arrows ----------


class Node(_Spec):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    text: str = Field(min_length=1, max_length=80)
    shape: Literal["box", "circle"] = "box"
    colour: ColourRole = "c"
    """The fill's role (drawn light)."""


class Edge(_Spec):
    source: str
    target: str
    label: str | None = Field(default=None, max_length=20)


class Structure(_Spec):
    kind: Literal["structure"] = "structure"
    nodes: tuple[Node, ...] = Field(min_length=2, max_length=20)
    edges: tuple[Edge, ...] = Field(min_length=1, max_length=30)
    flow: Literal["down", "right"] = "down"
    """The direction the textbook reads it in. A layout may turn it to fit a screen."""

    @model_validator(mode="after")
    def _edges_join_nodes(self) -> Structure:
        ids = [n.id for n in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("node ids repeat")
        dangling = [e for e in self.edges if e.source not in ids or e.target not in ids]
        if dangling:
            raise ValueError(f"edges to nodes that do not exist: {dangling}")
        return self


# ---------- the diagram kind: parts drawn as given, labels placed by layout ----------


class PolygonPart(_Spec):
    kind: Literal["polygon"] = "polygon"
    points: tuple[Point, ...] = Field(min_length=3, max_length=40)


class PathPart(_Spec):
    """An open line through the points; ``smooth`` draws a curve through them."""

    kind: Literal["path"] = "path"
    points: tuple[Point, ...] = Field(min_length=2, max_length=40)
    smooth: bool = False


class CirclePart(_Spec):
    kind: Literal["circle"] = "circle"
    centre: Point
    r: float = Field(gt=0)


class RectPart(_Spec):
    kind: Literal["rect"] = "rect"
    corner: Point
    """Top-left, in the diagram's units (y grows down)."""
    size: tuple[Annotated[float, Field(gt=0)], Annotated[float, Field(gt=0)]]


PartShape = Annotated[PolygonPart | PathPart | CirclePart | RectPart, Field(discriminator="kind")]


class Part(_Spec):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    shape: PartShape
    stroke: ColourRole | None = "ink"
    """None draws a filled part with no outline (a traced cutout's colour areas)."""
    fill: ColourRole | None = None
    weight: Literal["thin", "normal"] = "normal"


class Callout(_Spec):
    """A label with an arrow pointing at ``at`` (a point in the diagram's units, on or inside the ``part``)."""

    text: str = Field(min_length=1, max_length=30)
    part: str
    at: Point


class Diagram(_Spec):
    kind: Literal["diagram"] = "diagram"
    parts: tuple[Part, ...] = Field(min_length=1, max_length=40)
    callouts: tuple[Callout, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def _callouts_name_parts(self) -> Diagram:
        ids = {p.id for p in self.parts}
        unknown = [c.part for c in self.callouts if c.part not in ids]
        if unknown:
            raise ValueError(f"callouts point at parts that do not exist: {unknown}")
        return self


class CutoutCallout(_Spec):
    """A label pointing at a point of the picture, given as fractions of its width and height (0–1, y down)."""

    text: str = Field(min_length=1, max_length=30)
    at: tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]]


class Cutout(_Spec):
    """A textbook illustration cut out of its page, repainted in the theme's colours and traced into shapes, with our own
    callout labels. Code does all of it (``cutout.py``); a model only chooses it and names the callouts."""

    kind: Literal["cutout"] = "cutout"
    image: str = Field(min_length=1)
    """The crop's PNG (set by code, never by a model)."""
    callouts: tuple[CutoutCallout, ...] = Field(default=(), max_length=12)
    colours: int = Field(default=10, ge=3, le=12)
    """How many colours the picture is repainted in (each a theme hue at its own lightness)."""


class Crop(_Spec):
    """Keep the textbook's own picture: a photo, an illustration of people or a scene, anything the other kinds cannot
    describe. Code fits the crop to each screen; nothing is redrawn."""

    kind: Literal["crop"] = "crop"
    image: str = Field(min_length=1)
    """The crop's PNG, as a path under the data directory (set by code, never by a model)."""
    has_text: bool = False
    """The picture has printed words or numbers in it, which must stay readable once it is shrunk."""


# ---------- words and pictures: text boxes, mind maps and picture cards ----------

Fraction = Annotated[float, Field(ge=0, le=1)]
Region = tuple[Fraction, Fraction, Fraction, Fraction]
"""left, top, right, bottom of a part of the figure's picture, each 0–1 of the picture the model was shown."""


class TextBlock(_Spec):
    """Printed sentences in a box or a shaded note, set again in the theme's font at a size each screen can read. Every
    word is the textbook's own; a blank to fill stays a blank (``____``)."""

    kind: Literal["text_box"] = "text_box"
    heading: str | None = Field(default=None, max_length=60)
    """A heading printed in the box, if any."""
    paragraphs: tuple[Annotated[str, Field(min_length=1, max_length=400)], ...] = Field(min_length=1, max_length=8)
    colour: ColourRole = "b"
    """The box's tint."""


class MindMap(_Spec):
    """A centre joined by lines to boxes of words around it (a web or spider diagram). The centre is printed words, or a
    picture: then ``picture`` is where it is in the figure, and code cuts it out."""

    kind: Literal["mind_map"] = "mind_map"
    centre: str | None = Field(default=None, max_length=60)
    picture: Region | None = None
    branches: tuple[Annotated[str, Field(min_length=1, max_length=120)], ...] = Field(min_length=2, max_length=10)
    """Each box's words, clockwise from the top."""
    colour: ColourRole = "a"
    image: str = ""
    """The figure's picture (set by code, never by a model)."""

    @model_validator(mode="after")
    def _a_centre(self) -> MindMap:
        if (self.centre is None) == (self.picture is None):
            raise ValueError("a mind map's centre is either printed words (centre) or a picture (picture)")
        return self


class Card(_Spec):
    picture: Region
    """Where the card's picture is in the figure: the picture only, not its printed label."""
    label: str | None = Field(default=None, max_length=40)
    """The word printed on or under the card, if any."""


class Cards(_Spec):
    """Picture cards in reading order (a row of animals, objects to sort, pictures to choose from), each cut out of the
    figure and drawn with its printed label under it. Code arranges them in a grid that suits each screen."""

    kind: Literal["cards"] = "cards"
    cards: tuple[Card, ...] = Field(min_length=1, max_length=16)
    image: str = ""
    """The figure's picture (set by code, never by a model)."""


SubFigure = Annotated[Sequence | Structure | Diagram | TextBlock | Cards, Field(discriminator="kind")]


class Panel(_Spec):
    label: str | None = Field(default=None, max_length=40)
    """The panel's printed name, such as a table row's label."""
    figure: SubFigure


class Panels(_Spec):
    """Several figures printed together (a table of examples, a labelled set): one band each, top to bottom. On a screen
    too small to show them all readably, each panel becomes a picture of its own."""

    kind: Literal["panels"] = "panels"
    panels: tuple[Panel, ...] = Field(min_length=2, max_length=8)


Figure = Annotated[
    Sequence | Structure | Diagram | Panels | TextBlock | MindMap | Cards | Cutout | Crop, Field(discriminator="kind")
]
DrawnFigure = Annotated[
    Sequence | Structure | Diagram | Panels | TextBlock | MindMap | Cards, Field(discriminator="kind")
]
NEEDS_PICTURE = (MindMap, Cards)
"""Drawn kinds that cut parts out of the figure's picture: code gives them its path."""


# ---------- the spec ----------


class Source(_Spec):
    """Where the textbook prints the figure: a PDF page (1-based) and the figure's box as fractions of the page."""

    book: str
    pdf: str
    """The PDF's file name (the file itself never enters the repo)."""
    pdf_page: int = Field(ge=1)
    crop: tuple[float, float, float, float]
    """left, top, right, bottom, each 0–1."""


class SceneSpec(_Spec):
    version: Literal["scene-spec/1"] = SPEC_VERSION
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str = Field(max_length=60)
    caption: str | None = Field(default=None, max_length=90)
    figure: Figure
    source: Source


# ---------- what the model answers for one textbook figure ----------


class SpecReply(_Spec):
    """The model's answer for one selected figure: the route it should take, and what that route needs.

    - ``draw``: redraw it from ``figure`` (a scene spec figure).
    - ``cutout``: cut the illustration out of its page and repaint it; ``callouts`` are the labels the textbook points
      at its parts, at fractions of the picture the model was shown.
    - ``crop``: keep the textbook's picture.
    Code adds the id, version, source and image paths, checks the route can work, and falls back (draw → cutout →
    crop) when it cannot.
    """

    decision: Literal["draw", "cutout", "crop"]
    why: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=60)
    caption: str | None = Field(default=None, max_length=90)
    has_text: bool = False
    """The picture itself has printed words or numbers in it."""
    figure: DrawnFigure | None = None
    callouts: tuple[CutoutCallout, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def _fields_match_decision(self) -> SpecReply:
        if (self.decision == "draw") != (self.figure is not None):
            raise ValueError("a 'draw' answer has a figure, and only a 'draw' answer")
        if self.callouts and self.decision != "cutout":
            raise ValueError("only a 'cutout' answer has callouts")
        return self


class WireCallout(BaseModel):
    text: str
    x: float
    """0 at the picture's left edge, 1 at its right."""
    y: float
    """0 at the picture's top, 1 at its bottom."""


class SpecReplyWire(BaseModel):
    """What the model is asked to fill. Gemini's structured output refuses the figure kinds' nested unions and point
    pairs, so ``figure`` travels as a JSON string and callouts as flat objects; ``SpecReplyParsed`` checks both against
    the full schema, and a reply that does not fit goes back to the model with the errors (the backend's repair loop)."""

    decision: Literal["draw", "cutout", "crop"]
    why: str
    title: str
    caption: str | None
    has_text: bool
    figure: str | None
    """For ``draw``: the figure as JSON, one of the kinds in the scene spec's JSON Schema."""
    callouts: list[WireCallout] | None
    """For ``cutout``: the labels the textbook points at the picture's parts."""


class SpecReplyParsed(_Spec):
    decision: Literal["draw", "cutout", "crop"]
    why: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=60)
    caption: str | None = Field(default=None, max_length=90)
    has_text: bool = False
    figure: Json[DrawnFigure] | None = None
    callouts: list[WireCallout] | None = None

    def reply(self) -> SpecReply:
        data = self.model_dump(exclude={"callouts"})
        data["callouts"] = [{"text": c.text, "at": (c.x, c.y)} for c in self.callouts or ()]
        return SpecReply.model_validate(data)
