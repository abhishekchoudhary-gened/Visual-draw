"""A run: one chapter going through the pipeline. Each lives in ``<data>/runs/<id>/run.json``, its files beside it.

Files are named relative to the data directory, which the app serves at ``/files``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from visual_draw.stages import StageId


class Counts(BaseModel):
    found: int = 0
    """Figures extracted from the chapter."""
    selected: int = 0
    """Figures chosen for redrawing."""
    done: int = 0
    """Selected figures with a web picture that passes every check (what the portal shows)."""
    failed: int = 0
    device_ready: int = 0
    """Of those, figures whose device picture passes as one page."""
    device_pages: int = 0
    """Figures whose device picture is readable over a few pages."""
    web_only: int = 0
    """Figures with no readable device picture: the device skips them."""


class CheckResult(BaseModel):
    name: str
    ok: bool
    detail: str


class TargetResult(BaseModel):
    """One figure on one screen with one layout engine."""

    ok: bool
    problems: list[str] = Field(default_factory=list)
    checks: list[CheckResult] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict)
    """format (svg, png, jpeg) -> path under the data directory, for the first (usually only) page."""
    pages: list[dict[str, str]] = Field(default_factory=list)
    """Every page's files, when panels did not fit this screen as one picture."""
    engine: str = ""
    rows: int = 0
    solver_ms: float = 0
    seconds: float = 0
    """Wall-clock time to lay it out, render and check it on this screen."""
    look: dict = Field(default_factory=dict)
    """What its colour and outline came to: ``colour`` (theme, repainted, as printed), ``outline`` (crayon, none) and,
    for a cutout, its shapes, colour roles and repaint shift (how far the colours moved; under about 10 it looks much like
    the printed picture)."""


class Attempt(BaseModel):
    """One route tried for a figure (``routes.py``)."""

    route: str
    ok: bool
    why: str
    """Why it passed, or what failed (a check per screen, or why it could not be tried)."""
    seconds: float = 0
    """Wall-clock time this route took: its feasibility check, or its draw on both screens."""


class FigureResult(BaseModel):
    id: str
    title: str
    kind: str = ""
    """sequence, structure or diagram, once it has a spec."""
    source: str
    """Where the textbook prints it, for a person: book and page."""
    stage: StageId
    ok: bool
    role: str | None = None
    """What production's role step proposed: teaching, exercise, reference or decorative."""
    reason: str | None = None
    selected: bool | None = None
    """Chosen for redrawing (every role but decorative, as production)."""
    crops: list[str] = Field(default_factory=list)
    """The group's textbook crops (paths under the data directory); ``textbook`` is the first."""
    alt_text: list[str] = Field(default_factory=list)
    decision: str | None = None
    """The model's choice for a selected figure: ``draw`` (from a scene spec), ``cutout`` or ``crop`` (the textbook's
    picture)."""
    route: str | None = None
    """The route the figure took: the model's choice, a fallback below it, or the reviewer's."""
    reviewer_route: str | None = None
    """The route a reviewer chose for it, which replaces the model's choice and its fallbacks."""
    attempts: list[Attempt] = Field(default_factory=list)
    """Every route tried, in order, and how each fared on the screens still looking for a picture."""
    device_route: str | None = None
    """The device picture's route: the web's, or one further down the ladder."""
    device_status: str | None = None
    """``ready`` (one page), ``pages`` (readable over a few) or ``web only`` (the device skips the figure)."""
    decision_why: str | None = None
    """The model's one-sentence reason, or why there is no answer."""
    spec: dict = Field(default_factory=dict)
    """The scene spec it was drawn from."""
    textbook: str | None = None
    """The textbook's own figure, cropped from the PDF (path under the data directory)."""
    production: str | None = None
    """Production's picture of the same figure, once exported."""
    production_info: dict | None = None
    """What production has for it: its target, review state, model and device image (Stage 6)."""
    results: dict[str, TargetResult] = Field(default_factory=dict)
    """screen (web, device) -> result."""
    model: dict = Field(default_factory=dict)
    """The model's work for it: seconds (repairs included), calls, repairs, retries and tokens; ``cached`` when its
    answer came from the cache with no call."""
    timings: dict[str, float] = Field(default_factory=dict)
    """Seconds per step: ``model``, ``picture`` (the group's picture), ``routes`` (every route tried), ``total``."""


class Progress(BaseModel):
    stage: str
    done: int
    total: int


class Run(BaseModel):
    id: str
    chapter: str
    created_at: datetime
    stage: StageId
    """The stage the run is in now (or finished at)."""
    finished: bool = False
    progress: Progress | None = None
    """Within the current stage, e.g. pages read so far."""
    error: str | None = None
    """Why the run stopped, when it failed."""
    source: dict = Field(default_factory=dict)
    """What was uploaded: book, subject, grade, chapter and pages."""
    models: dict = Field(default_factory=dict)
    """The models and prompts used, and the model usage."""
    notes: list[str] = Field(default_factory=list)
    production: dict | None = None
    """The comparison with production's figures for the same chapter (Stage 6)."""
    counts: Counts = Field(default_factory=Counts)
    by_hand: list[StageId] = Field(default_factory=list)
    """Stages a person did instead of the pipeline (hand-written example specs)."""
    figures: list[FigureResult] = Field(default_factory=list)


def run_dir(data_dir: Path, run_id: str) -> Path:
    return data_dir / "runs" / run_id


def save_run(data_dir: Path, run: Run) -> None:
    path = run_dir(data_dir, run.id) / "run.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(run.model_dump_json(indent=2), encoding="utf-8")


def load_run(data_dir: Path, run_id: str) -> Run:
    return Run.model_validate_json((run_dir(data_dir, run_id) / "run.json").read_text(encoding="utf-8"))


def list_runs(data_dir: Path) -> list[Run]:
    """Every readable run, newest first. A run.json that no longer parses is skipped, not fatal."""
    runs: list[Run] = []
    for path in sorted((data_dir / "runs").glob("*/run.json")):
        try:
            runs.append(Run.model_validate_json(path.read_text(encoding="utf-8")))
        except (OSError, ValidationError):
            continue
    return sorted(runs, key=lambda r: r.created_at, reverse=True)
