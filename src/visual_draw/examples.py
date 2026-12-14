"""The example specs (``specs/examples``), hand-written from real textbook figures, drawn on both screens and saved as
the ``examples`` run. Each spec names its PDF; the PDFs stay where they are (never copied into the repo), and the
textbook's own figure is cropped from them for the side-by-side. Nothing here calls a model.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pypdfium2

from visual_draw.draw.pipeline import TargetName, draw
from visual_draw.draw.spec import SceneSpec
from visual_draw.runs import CheckResult, Counts, FigureResult, Run, TargetResult, run_dir, save_run
from visual_draw.theme import load_theme

SPECS_DIR = Path(__file__).resolve().parents[2] / "specs" / "examples"
RUN_ID = "examples"
TARGETS: tuple[TargetName, ...] = ("web", "device")


def load_specs(specs_dir: Path = SPECS_DIR) -> list[SceneSpec]:
    return [SceneSpec.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(specs_dir.glob("*.json"))]


def crop(pdf_path: Path, spec: SceneSpec, out: Path) -> bool:
    """The textbook's figure, cut from its page; False when the PDF is not there."""
    if not pdf_path.is_file():
        return False
    page = pypdfium2.PdfDocument(pdf_path)[spec.source.pdf_page - 1].render(scale=2).to_pil()
    left, top, right, bottom = spec.source.crop
    w, h = page.size
    page.crop((round(left * w), round(top * h), round(right * w), round(bottom * h))).save(out)
    return True


def run_examples(pdf_dir: Path, data_dir: Path) -> Run:
    theme = load_theme()
    specs = load_specs()
    root = run_dir(data_dir, RUN_ID)
    figures: list[FigureResult] = []
    for spec in specs:
        fig_dir = root / spec.id
        fig_dir.mkdir(parents=True, exist_ok=True)
        has_crop = crop(pdf_dir / spec.source.pdf, spec, fig_dir / "textbook.png")
        results: dict[str, TargetResult] = {}
        for name in TARGETS:
            drawn = draw(spec, name, theme)
            files: dict[str, str] = {}
            for fmt, data in (("svg", drawn.svg.encode()), ("png", drawn.png), ("jpeg", drawn.jpeg)):
                if data:
                    path = fig_dir / f"{name}.{'jpg' if fmt == 'jpeg' else fmt}"
                    path.write_bytes(data)
                    files[fmt] = str(path.relative_to(data_dir))
            results[name] = TargetResult(
                ok=drawn.ok, problems=drawn.problems, files=files, engine=drawn.engine, rows=drawn.rows,
                solver_ms=drawn.solver_ms, checks=[CheckResult(name=c.name, ok=c.ok, detail=c.detail) for c in drawn.checks],
            )
        figures.append(
            FigureResult(
                id=spec.id, title=spec.title, kind=spec.figure.kind, spec=spec.model_dump(mode="json"),
                source=f"{spec.source.book}, PDF page {spec.source.pdf_page}", stage="checks",
                ok=all(r.ok for r in results.values()),
                textbook=str((fig_dir / "textbook.png").relative_to(data_dir)) if has_crop else None, results=results,
            )
        )
    done = sum(f.ok for f in figures)
    run = Run(
        id=RUN_ID, chapter="Examples: hand-written specs of real textbook figures", created_at=datetime.now(UTC),
        stage="checks", finished=True, by_hand=["extract", "select", "spec"],
        counts=Counts(found=len(specs), selected=len(specs), done=done, failed=len(specs) - done), figures=figures,
    )
    save_run(data_dir, run)
    return run
