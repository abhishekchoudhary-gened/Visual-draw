"""A run: one uploaded chapter going through the pipeline. Each lives in ``<data>/runs/<id>/run.json``.

Runs are only read here for now; Stage 3 starts creating them from an upload.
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
    failed: int = 0


class Run(BaseModel):
    id: str
    chapter: str
    created_at: datetime
    stage: StageId
    """The stage the run is in now (or finished at)."""
    counts: Counts = Field(default_factory=Counts)


def list_runs(data_dir: Path) -> list[Run]:
    """Every readable run, newest first. A run.json that no longer parses is skipped, not fatal."""
    runs: list[Run] = []
    for path in sorted((data_dir / "runs").glob("*/run.json")):
        try:
            runs.append(Run.model_validate_json(path.read_text(encoding="utf-8")))
        except (OSError, ValidationError):
            continue
    return sorted(runs, key=lambda r: r.created_at, reverse=True)
