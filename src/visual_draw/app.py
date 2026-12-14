"""The experiment's web app: a small JSON API and the static page that shows runs and pictures."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from visual_draw.runs import Run, list_runs
from visual_draw.stages import STAGES, Stage
from visual_draw.theme import Theme, load_theme

REPO_DIR = Path(__file__).resolve().parents[2]
UI_DIR = Path(__file__).parent / "ui"


def data_dir() -> Path:
    """Where uploads and run outputs live: ``VD_DATA_DIR``, else ``data/`` in the repo (git-ignored)."""
    return Path(os.environ.get("VD_DATA_DIR") or REPO_DIR / "data")


def create_app(data: Path | None = None) -> FastAPI:
    root = data or data_dir()
    theme = load_theme()  # a broken theme stops the app at start, not at the first picture
    app = FastAPI(title="Visual-draw", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "theme": theme.version}

    @app.get("/api/theme")
    def get_theme() -> Theme:
        return theme

    @app.get("/api/stages")
    def get_stages() -> list[Stage]:
        return list(STAGES)

    @app.get("/api/runs")
    def get_runs() -> list[Run]:
        return list_runs(root)

    root.mkdir(parents=True, exist_ok=True)
    app.mount("/files", StaticFiles(directory=root), name="files")
    app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
    return app
