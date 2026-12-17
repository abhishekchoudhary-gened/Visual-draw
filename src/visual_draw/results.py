"""Saving a drawn figure: every page's files under the figure's folder, and the result the run records."""

from __future__ import annotations

from pathlib import Path

from visual_draw.draw.pipeline import Drawn
from visual_draw.runs import CheckResult, TargetResult


def save_drawn(drawn: Drawn, fig_dir: Path, data_dir: Path) -> TargetResult:
    """``web.png`` / ``device.jpg`` for the first page, ``device-2.jpg`` and on for the next ones."""
    pages: list[dict[str, str]] = []
    for n, page in enumerate(drawn.pages, start=1):
        stem = drawn.target if n == 1 else f"{drawn.target}-{n}"
        files: dict[str, str] = {}
        for fmt, data in (("svg", page.svg.encode()), ("png", page.png), ("jpeg", page.jpeg)):
            if data:
                path = fig_dir / f"{stem}.{'jpg' if fmt == 'jpeg' else fmt}"
                path.write_bytes(data)
                files[fmt] = str(path.relative_to(data_dir))
        pages.append(files)
    return TargetResult(
        ok=drawn.ok, problems=drawn.problems, files=pages[0] if pages else {}, pages=pages, engine=drawn.engine,
        rows=drawn.rows, solver_ms=drawn.solver_ms, seconds=drawn.seconds,
        look=drawn.look or ({"colour": "theme", "outline": "crayon"} if drawn.pages else {}),
        checks=[CheckResult(name=c.name, ok=c.ok, detail=c.detail) for c in drawn.checks],
    )
