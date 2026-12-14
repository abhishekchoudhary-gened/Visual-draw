"""Stage 1: draw the hand-written spike specs with both layout engines on both screens, and save them as a run.

The textbook's own figure is cropped from the chapter PDF for the side-by-side; the PDF stays where it is (never copied
into the repo). Nothing here calls a model.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pypdfium2

from visual_draw.draw.layout import Engine
from visual_draw.draw.pipeline import TargetName, draw
from visual_draw.draw.spec import FigureSpec
from visual_draw.runs import CheckResult, Counts, FigureResult, Run, TargetResult, run_dir, save_run
from visual_draw.theme import load_theme

SPECS_DIR = Path(__file__).resolve().parents[2] / "specs" / "spike"
RUN_ID = "spike"
ENGINES: tuple[Engine, ...] = ("grid", "penrose")
TARGETS: tuple[TargetName, ...] = ("web", "device")


def load_specs(specs_dir: Path = SPECS_DIR) -> list[FigureSpec]:
    return [FigureSpec.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(specs_dir.glob("*.json"))]


def crop(pdf: pypdfium2.PdfDocument, spec: FigureSpec, out: Path) -> None:
    page = pdf[spec.source.pdf_page - 1].render(scale=2).to_pil()
    left, top, right, bottom = spec.source.crop
    w, h = page.size
    page.crop((round(left * w), round(top * h), round(right * w), round(bottom * h))).save(out)


def run_spike(pdf_path: Path, data_dir: Path) -> Run:
    theme = load_theme()
    specs = load_specs()
    root = run_dir(data_dir, RUN_ID)
    pdf = pypdfium2.PdfDocument(pdf_path)
    figures: list[FigureResult] = []
    for spec in specs:
        fig_dir = root / spec.id
        fig_dir.mkdir(parents=True, exist_ok=True)
        crop(pdf, spec, fig_dir / "textbook.png")
        results: dict[str, dict[str, TargetResult]] = {}
        for engine in ENGINES:
            results[engine] = {}
            for name in TARGETS:
                drawn = draw(spec, name, theme, engine)
                files: dict[str, str] = {}
                for fmt, data in (("svg", drawn.svg.encode()), ("png", drawn.png), ("jpeg", drawn.jpeg)):
                    if data:
                        path = fig_dir / f"{engine}-{name}.{'jpg' if fmt == 'jpeg' else fmt}"
                        path.write_bytes(data)
                        files[fmt] = str(path.relative_to(data_dir))
                results[engine][name] = TargetResult(
                    ok=drawn.ok, problems=drawn.problems, files=files, rows=drawn.rows, solver_ms=drawn.solver_ms,
                    checks=[CheckResult(name=c.name, ok=c.ok, detail=c.detail) for c in drawn.checks],
                )
        figures.append(
            FigureResult(
                id=spec.id, title=spec.title, source=f"{spec.source.book}, PDF page {spec.source.pdf_page}",
                stage="checks", ok=all(r.ok for by in results.values() for r in by.values()),
                textbook=str((fig_dir / "textbook.png").relative_to(data_dir)), results=results,
            )
        )
    done = sum(f.ok for f in figures)
    run = Run(
        id=RUN_ID, chapter=f"Stage 1 spike: {specs[0].source.book}" if specs else "Stage 1 spike",
        created_at=datetime.now(UTC), stage="checks", finished=True, by_hand=["extract", "select", "spec"],
        counts=Counts(found=len(specs), selected=len(specs), done=done, failed=len(specs) - done), figures=figures,
    )
    save_run(data_dir, run)
    return run
