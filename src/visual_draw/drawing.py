"""Stage 4 of a chapter run: the model writes a scene spec for each selected figure (or keeps the textbook crop), then
the compiler draws it on both screens and checks it. Works on any run that has finished selection.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from visual_draw.draw.pipeline import draw
from visual_draw.draw.spec import Crop, SceneSpec, Source, SpecReply
from visual_draw.extract import ExtractError, write_specs
from visual_draw.runs import CheckResult, FigureResult, Progress, Run, TargetResult, load_run, run_dir
from visual_draw.settings import Settings
from visual_draw.theme import load_theme

PROMPT = Path(__file__).parent / "prompts" / "scene_spec_v2.md"
GAP_PX = 24


def _group_picture(paths: list[Path], out: Path) -> Path:
    """One picture for a group: its crops side by side on white (a group of one is its crop)."""
    if len(paths) == 1:
        return paths[0]
    images = [Image.open(p).convert("RGB") for p in paths]
    height = max(im.height for im in images)
    sheet = Image.new("RGB", (sum(im.width for im in images) + GAP_PX * (len(images) - 1), height), "white")
    x = 0
    for im in images:
        sheet.paste(im, (x, (height - im.height) // 2))
        x += im.width + GAP_PX
    sheet.save(out)
    return out


def _source(run: Run, group: dict) -> Source:
    first = group["crops"][0]
    ymin, xmin, ymax, xmax = first["box"]
    return Source(
        book=run.chapter, pdf=run.source.get("pdf_file", "source.pdf"), pdf_page=first["pdf_page"],
        crop=(xmin / 1000, ymin / 1000, xmax / 1000, ymax / 1000),
    )


def spec_and_draw(data_dir: Path, run_id: str, settings: Settings, update) -> None:
    """Write specs for the run's selected figures and draw them. ``update(**changes)`` saves the run."""
    root = run_dir(data_dir, run_id)
    run = load_run(data_dir, run_id)
    extracted = json.loads((root / "extract" / "result.json").read_text(encoding="utf-8"))
    groups = {g["id"]: g for g in extracted["groups"]}
    chosen = [f for f in run.figures if f.selected]
    if not chosen:
        update(stage="checks", finished=True, progress=None)
        return

    def on_progress(stage: str, done: int, total: int) -> None:
        update(stage="spec", progress=Progress(stage=stage, done=done, total=total))

    update(stage="spec", finished=False, error=None, progress=Progress(stage="spec", done=0, total=len(chosen)))
    job = {
        "out_dir": str(root / "specs"), "cache_dir": str(data_dir / "backend-cache"), "prompt": str(PROMPT),
        "figures": [
            {
                "id": f.id, "role": f.role, "crops": [str(root / "extract" / c["file"]) for c in groups[f.id]["crops"]],
                "printed_text": [c["printed_text"] for c in groups[f.id]["crops"]],
                "description": [c["description"] for c in groups[f.id]["crops"]],
                "neighbouring_text": groups[f.id]["neighbouring_text"],
            }
            for f in chosen
        ],
    }
    try:
        answers = {a["id"]: a for a in write_specs(job, settings, on_progress)["figures"]}
    except (ExtractError, OSError, ValueError) as exc:
        update(error=str(exc)[-2000:], finished=True, progress=None)
        return
    specs_meta = json.loads((root / "specs" / "specs.json").read_text(encoding="utf-8"))

    theme = load_theme()
    figures = {f.id: f for f in run.figures}
    for n, f in enumerate(chosen, start=1):
        update(stage="checks", progress=Progress(stage="draw", done=n - 1, total=len(chosen)))
        figures[f.id] = _draw_one(f, answers[f.id], groups[f.id], run, root, data_dir, theme)
        update(figures=list(figures.values()))
    drawn = [figures[f.id] for f in chosen]
    done = sum(f.ok for f in drawn)
    counts = run.counts.model_copy(update={"done": done, "failed": len(drawn) - done})
    models = run.models | {"spec_model": specs_meta["model"], "spec_prompt": specs_meta["prompt"],
                           "spec_usage": specs_meta["usage"]}
    update(stage="checks", finished=True, progress=None, counts=counts, models=models)


def _draw_one(f: FigureResult, answer: dict, group: dict, run: Run, root: Path, data_dir: Path, theme) -> FigureResult:
    if "error" in answer:
        return f.model_copy(update={"stage": "spec", "ok": False, "decision": None, "decision_why": answer["error"]})
    reply = SpecReply.model_validate(answer["reply"])
    fig_dir = root / "drawn" / f.id.replace(":", "-").replace("/", "-")
    fig_dir.mkdir(parents=True, exist_ok=True)
    if reply.decision == "crop":
        shown = [root / "extract" / c.get("tight_file", c["file"]) for c in group["crops"]]
        picture = _group_picture(shown, fig_dir / "group.png")
        figure = Crop(image=str(picture), has_text=reply.has_text)
    else:
        figure = reply.figure
    spec_id = "".join(ch if ch.isalnum() else "-" for ch in f.id.lower()).strip("-")
    spec = SceneSpec(id=spec_id, title=reply.title, caption=reply.caption, figure=figure, source=_source(run, group))
    (fig_dir / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    results: dict[str, TargetResult] = {}
    for name in ("web", "device"):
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
    return f.model_copy(update={
        "stage": "checks", "ok": all(r.ok for r in results.values()), "kind": spec.figure.kind,
        "spec": spec.model_dump(mode="json"), "results": results, "decision": reply.decision,
        "decision_why": reply.why,
    })
