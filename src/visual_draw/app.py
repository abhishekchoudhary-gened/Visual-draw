"""The experiment's web app: a small JSON API and the static page that shows runs and pictures."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from visual_draw.chapter import ChapterUpload, create_run, redraw, start
from visual_draw.drawing import NeedsModel
from visual_draw.routes import Route
from visual_draw.runs import FigureResult, Run, list_runs, load_run, run_dir
from visual_draw.settings import Settings, load_settings
from visual_draw.showcase import load_showcase
from visual_draw.stages import STAGES, Stage
from visual_draw.theme import Theme, load_theme

REPO_DIR = Path(__file__).resolve().parents[2]
UI_DIR = Path(__file__).parent / "ui"


def data_dir() -> Path:
    """Where uploads and run outputs live: ``VD_DATA_DIR``, else ``data/`` in the repo (git-ignored)."""
    return Path(os.environ.get("VD_DATA_DIR") or REPO_DIR / "data")


MAX_PDF_BYTES = 60 * 2**20


class RouteChoice(BaseModel):
    route: Route | None
    """The route a reviewer chose for a figure; null hands it back to the model's choice."""


def create_app(data: Path | None = None, settings: Settings | None = None, start_runs: bool = True) -> FastAPI:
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

    @app.post("/api/runs", status_code=202)
    async def post_run(
        pdf: Annotated[UploadFile, File()],
        book_title: Annotated[str, Form()],
        subject: Annotated[str, Form()],
        grade: Annotated[int, Form()],
        chapter_number: Annotated[int, Form()],
        chapter_title: Annotated[str, Form()],
        board: Annotated[str, Form()] = "cbse",
        publisher: Annotated[str, Form()] = "ncert",
        first_page: Annotated[int | None, Form()] = None,
        last_page: Annotated[int | None, Form()] = None,
    ) -> Run:
        """Upload a chapter PDF and start its run in the background; poll ``/api/runs`` for progress."""
        data = await pdf.read()
        if not data.startswith(b"%PDF") or len(data) > MAX_PDF_BYTES:
            raise HTTPException(422, f"expected a PDF of at most {MAX_PDF_BYTES // 2**20} MB")
        try:
            upload = ChapterUpload(
                book_title=book_title, board=board, publisher=publisher, subject=subject, grade=grade,
                chapter_number=chapter_number, chapter_title=chapter_title, first_page=first_page, last_page=last_page,
            )
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_url=False, include_context=False)) from exc
        run = create_run(root, upload, data, pdf.filename or "chapter.pdf")
        if start_runs:
            start(root, run.id, settings or load_settings())
        return run

    @app.get("/api/showcase")
    def get_showcase() -> dict:
        """The showcase page's content, once built (``vd showcase``)."""
        built = load_showcase(root)
        if built is None:
            raise HTTPException(404, "no showcase yet: run `uv run vd showcase --pdf-dir <folder of textbook PDFs>`")
        return built

    @app.post("/api/runs/{run_id}/draw", status_code=202)
    def post_draw(run_id: str) -> Run:
        """Stage 4 on a run that has finished selection (write specs, draw, check), in the background."""
        try:
            run = load_run(root, run_id)
        except (OSError, ValidationError) as exc:
            raise HTTPException(404, "no such run") from exc
        if not run.finished or run.stage not in ("select", "checks", "spec") or not (run_dir(root, run_id) / "extract").is_dir():
            raise HTTPException(409, "the run has not finished selection")
        if start_runs:
            start(root, run_id, settings or load_settings(), only_draw=True)
        return run

    @app.post("/api/runs/{run_id}/figures/{figure_id:path}/route")
    def post_route(run_id: str, figure_id: str, choice: RouteChoice) -> FigureResult:
        """A reviewer chooses a figure's route (draw, cutout or crop); it is drawn again at once, from the model's saved
        answer, and kept for every later draw of the run. Never calls the model: a route that needs it is refused."""
        try:
            load_run(root, run_id)
        except (OSError, ValidationError) as exc:
            raise HTTPException(404, "no such run") from exc
        try:
            return redraw(root, run_id, figure_id, choice.route)
        except KeyError as exc:
            raise HTTPException(404, "no such figure in this run") from exc
        except NeedsModel as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.middleware("http")
    async def revalidate(request, call_next):
        """The page and its scripts change as the experiment does: browsers check for a newer copy every time (cheap,
        the files carry ETags), so nobody is left looking at yesterday's UI."""
        response = await call_next(request)
        if not request.url.path.startswith("/files/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    root.mkdir(parents=True, exist_ok=True)
    app.mount("/files", StaticFiles(directory=root), name="files")
    app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
    return app
