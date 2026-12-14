"""The pipeline's stages, in order: the horizontal flow the UI draws for a run and for each figure.

Only ``select`` and ``spec`` call a model. Everything after the spec is deterministic code.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

StageId = Literal["upload", "extract", "select", "spec", "validate", "measure", "layout", "render", "device", "checks"]


class Stage(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: StageId
    label: str
    by: Literal["you", "code", "model"]
    scope: Literal["run", "figure"]
    """``run`` stages happen once per chapter; ``figure`` stages once per selected figure."""
    summary: str


STAGES: tuple[Stage, ...] = (
    Stage(id="upload", label="Upload", by="you", scope="run", summary="A chapter PDF"),
    Stage(id="extract", label="Extract", by="model", scope="run", summary="Pages read, figures and their text found"),
    Stage(id="select", label="Select", by="model", scope="run", summary="Each figure's role; all but decorative"),
    Stage(id="spec", label="Scene spec", by="model", scope="figure", summary="What to show, never where"),
    Stage(id="validate", label="Validate", by="code", scope="figure", summary="The spec against the schema"),
    Stage(id="measure", label="Measure text", by="code", scope="figure", summary="Every label, with the theme's font"),
    Stage(id="layout", label="Layout", by="code", scope="figure", summary="Positions for each screen"),
    Stage(id="render", label="Render", by="code", scope="figure", summary="SVG to PNG, no browser"),
    Stage(id="device", label="Device export", by="code", scope="figure", summary="Baseline JPEG in 16 px blocks"),
    Stage(id="checks", label="Checks", by="code", scope="figure", summary="Overlap, bounds, text size, repeatability"),
)
