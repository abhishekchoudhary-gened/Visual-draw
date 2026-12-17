"""A chapter run: an uploaded PDF taken through the pipeline's stages, saving the run after every step so the UI can
follow it: upload, extract and select (Stage 3), then the scene specs and drawing (Stage 4, ``drawing.py``).
"""

from __future__ import annotations

import hashlib
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from visual_draw.drawing import redraw_figure, spec_and_draw
from visual_draw.extract import ExtractError, extract
from visual_draw.runs import Counts, FigureResult, Progress, Run, load_run, run_dir, save_run
from visual_draw.settings import Settings

SELECTED_ROLES = ("teaching", "exercise", "reference")
"""What production redraws: every role but decorative (its visual_targets)."""

_lock = threading.Lock()


class ChapterUpload(BaseModel):
    """What a person says about the PDF they upload. Nothing here is guessed."""

    book_title: str = Field(min_length=1, max_length=120)
    board: str = Field(default="cbse", pattern=r"^[a-z]+$")
    publisher: str = Field(default="ncert", pattern=r"^[a-z]+$")
    subject: str = Field(pattern=r"^[a-z ]+$")
    grade: int = Field(ge=1, le=12)
    chapter_number: int = Field(ge=1, le=40)
    chapter_title: str = Field(min_length=1, max_length=120)
    first_page: int | None = Field(default=None, ge=1)
    last_page: int | None = Field(default=None, ge=1)
    """The chapter's PDF pages; leave both empty for the whole file (but not an appended solutions section)."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "chapter"


def create_run(data_dir: Path, upload: ChapterUpload, pdf: bytes, filename: str) -> Run:
    now = datetime.now(UTC)
    run_id = f"{now:%Y%m%d-%H%M%S}-{_slug(upload.book_title)}-ch{upload.chapter_number}"
    root = run_dir(data_dir, run_id)
    root.mkdir(parents=True)
    (root / "source.pdf").write_bytes(pdf)
    sha = hashlib.sha256(pdf).hexdigest()
    run = Run(
        id=run_id, chapter=f"{upload.book_title}, Grade {upload.grade}, Ch {upload.chapter_number}: {upload.chapter_title}",
        created_at=now, stage="upload", source=upload.model_dump() | {"pdf_file": filename, "pdf_sha256": sha},
    )
    save_run(data_dir, run)
    return run


def _update(data_dir: Path, run_id: str, **changes) -> Run:
    with _lock:
        run = load_run(data_dir, run_id).model_copy(update=changes)
        save_run(data_dir, run)
        return run


def run_chapter(data_dir: Path, run_id: str, settings: Settings, draw: bool = True) -> None:
    """Extract, select and (``draw``) Stage 4, recording progress. A failure stops the run with its reason; it never
    raises."""
    root = run_dir(data_dir, run_id)
    run = load_run(data_dir, run_id)
    src = ChapterUpload.model_validate({k: v for k, v in run.source.items() if k not in ("pdf_file", "pdf_sha256")})
    stage_of = {"render": "extract", "read_pages": "extract", "select": "select"}

    def on_progress(stage: str, done: int, total: int) -> None:
        _update(data_dir, run_id, stage=stage_of.get(stage, "extract"), progress=Progress(stage=stage, done=done, total=total))

    _update(data_dir, run_id, stage="extract")
    job = {
        "pdf": str(root / "source.pdf"), "out_dir": str(root / "extract"), "cache_dir": str(data_dir / "backend-cache"),
        "book": {"board": src.board, "publisher": src.publisher, "title": src.book_title},
        "chapter": {"ordinal": src.chapter_number, "title": src.chapter_title,
                    "first_pdf_page": src.first_page, "last_pdf_page": src.last_page},
        "subject": src.subject, "grade": src.grade,
    }
    try:
        result = extract(job, settings, on_progress)
    except (ExtractError, OSError, ValueError) as exc:
        _update(data_dir, run_id, error=str(exc)[-2000:], finished=True, progress=None)
        return

    figures = []
    for group in result["groups"]:
        crops = [str((root / "extract" / c["file"]).relative_to(data_dir)) for c in group["crops"]]
        pages = sorted({c["pdf_page"] for c in group["crops"]})
        selected = group["role"] in SELECTED_ROLES
        figures.append(FigureResult(
            id=group["id"], title=f"Section {group['section']}: {group['section_title']}"[:80],
            source=f"PDF page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}",
            stage="spec" if selected else "select", ok=False, role=group["role"], reason=group["reason"],
            selected=selected, crops=crops, textbook=crops[0] if crops else None, alt_text=group["alt_text"],
        ))
    notes = [f"PDF pages no model could read: {result['unreadable_pages']}"] if result["unreadable_pages"] else []
    selected = sum(bool(f.selected) for f in figures)
    _update(
        data_dir, run_id, stage="select", finished=True, progress=None, figures=figures, notes=notes,
        counts=Counts(found=len(figures), selected=selected),
        models={"model": result["model"], "fallback_model": result["fallback_model"], "prompts": result["prompts"],
                "pages": result["pages"], "usage": result["usage"]},
    )
    if draw:
        draw_run(data_dir, run_id, settings)


def draw_run(data_dir: Path, run_id: str, settings: Settings) -> None:
    """Stage 4 on a run that has finished selection: specs, then drawing. Never raises; a failure stops the run."""
    try:
        spec_and_draw(data_dir, run_id, settings, lambda **changes: _update(data_dir, run_id, **changes))
    except Exception as exc:  # noqa: BLE001 - a background run records why it stopped
        _update(data_dir, run_id, error=f"{type(exc).__name__}: {exc}"[-2000:], finished=True, progress=None)


def redraw(data_dir: Path, run_id: str, figure_id: str, route) -> FigureResult:
    """A reviewer's route for one figure (None: the model's again), drawn now and saved with the run."""
    return redraw_figure(data_dir, run_id, figure_id, route, lambda **changes: _update(data_dir, run_id, **changes))


def start(data_dir: Path, run_id: str, settings: Settings, only_draw: bool = False) -> threading.Thread:
    target = draw_run if only_draw else run_chapter
    thread = threading.Thread(target=target, args=(data_dir, run_id, settings), daemon=True, name=f"run-{run_id}")
    thread.start()
    return thread
