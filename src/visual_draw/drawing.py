"""Stage 4 of a chapter run: the model chooses each selected figure's route (draw, with its scene spec; cutout; or
crop), then code tries that route on both screens, falling back down the ladder when it fails a check (``routes.py``).
Works on any run that has finished selection. A reviewer's route for a figure (``overrides.json`` beside the run)
replaces the model's, and ``redraw_figure`` applies one without calling the model.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image

from visual_draw.draw import node
from visual_draw.draw.spec import Source, SpecReply
from visual_draw.extract import ExtractError, write_specs
from visual_draw.routes import ROUTES, Route, choose
from visual_draw.runs import Counts, FigureResult, Progress, Run, load_run, run_dir
from visual_draw.settings import Settings
from visual_draw.sharp import sharp_picture
from visual_draw.theme import Theme, load_theme

PROMPT = Path(__file__).parent / "prompts" / "scene_spec_v5.md"
GAP_PX = 24
OVERRIDES = "overrides.json"


class NeedsModel(ValueError):
    """What was asked needs a model call, which is never made without a person asking for one."""


def load_overrides(root: Path) -> dict[str, Route]:
    path = root / OVERRIDES
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _save_override(root: Path, figure_id: str, route: Route | None) -> None:
    overrides = load_overrides(root)
    if route is None:
        overrides.pop(figure_id, None)
    else:
        overrides[figure_id] = route
    (root / OVERRIDES).write_text(json.dumps(overrides, indent=1), encoding="utf-8")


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
    overrides = load_overrides(root)
    figures = {f.id: f for f in run.figures}
    try:
        for n, f in enumerate(chosen, start=1):
            update(stage="checks", progress=Progress(stage="draw", done=n - 1, total=len(chosen)))
            figures[f.id] = _draw_one(f, answers[f.id], groups[f.id], run, root, data_dir, theme, overrides.get(f.id))
            update(figures=list(figures.values()))
    finally:
        node.stop()  # give the worker's memory back between runs
    models = run.models | {"spec_model": specs_meta["model"], "spec_prompt": specs_meta["prompt"],
                           "spec_usage": specs_meta["usage"]}
    update(stage="checks", finished=True, progress=None, counts=_counts(run.counts, figures.values()), models=models)


def _counts(counts: Counts, figures) -> Counts:
    drawn = [f for f in figures if f.selected]
    done = sum(f.ok for f in drawn)
    status = [f.device_status for f in drawn if f.ok]
    return counts.model_copy(update={
        "done": done, "failed": len(drawn) - done, "device_ready": status.count("ready"),
        "device_pages": status.count("pages"), "web_only": status.count("web only"),
    })


def redraw_figure(data_dir: Path, run_id: str, figure_id: str, route: Route | None, update) -> FigureResult:
    """Draw one figure again on the route a reviewer chose (None: back to the model's choice), from the model's saved
    answer: no model call. Raises ``KeyError`` for an unknown figure and ``NeedsModel`` when the route needs a spec
    the model has not written."""
    if route is not None and route not in ROUTES:
        raise ValueError(f"route must be one of {ROUTES}")
    root = run_dir(data_dir, run_id)
    run = load_run(data_dir, run_id)
    figures = {f.id: f for f in run.figures}
    f = figures[figure_id]
    specs = root / "specs" / "specs.json"
    answers = {a["id"]: a for a in json.loads(specs.read_text(encoding="utf-8"))["figures"]} if specs.is_file() else {}
    answer = answers.get(figure_id)
    if not f.selected or answer is None or "error" in answer:
        raise NeedsModel("the model has not answered for this figure yet: draw the run first")
    if route == "draw" and SpecReply.model_validate(answer["reply"]).figure is None:
        raise NeedsModel("drawing it needs a scene spec, and the model chose not to write one: that is one model call")
    extracted = json.loads((root / "extract" / "result.json").read_text(encoding="utf-8"))
    group = next(g for g in extracted["groups"] if g["id"] == figure_id)
    _save_override(root, figure_id, route)
    no_call = {"cached": True, "seconds": 0.0, "calls": 0}  # drawn again from the saved answer
    figures[figure_id] = _draw_one(f, answer | {"model": no_call}, group, run, root, data_dir, load_theme(), route)
    update(figures=list(figures.values()), counts=_counts(run.counts, figures.values()))
    return figures[figure_id]


def _draw_one(
    f: FigureResult, answer: dict, group: dict, run: Run, root: Path, data_dir: Path, theme: Theme,
    forced: Route | None = None,
) -> FigureResult:
    model = answer.get("model", {})
    if "error" in answer:
        return f.model_copy(update={"stage": "spec", "ok": False, "decision": None, "decision_why": answer["error"],
                                    "model": model, "timings": {"model": model.get("seconds", 0.0)}})
    started = time.perf_counter()
    reply = SpecReply.model_validate(answer["reply"])
    fig_dir = root / "drawn" / f.id.replace(":", "-").replace("/", "-")
    fig_dir.mkdir(parents=True, exist_ok=True)
    shown = [root / "extract" / c.get("tight_file", c["file"]) for c in group["crops"]]
    picture = _group_picture(shown, fig_dir / "group.png")
    picture_s = time.perf_counter() - started
    spec_id = "".join(ch if ch.isalnum() else "-" for ch in f.id.lower()).strip("-")
    base = {"id": spec_id, "title": reply.title, "caption": reply.caption, "source": _source(run, group)}
    routed = time.perf_counter()
    crops = group["crops"]
    sharp = sharp_picture(root / "source.pdf", crops[0]["pdf_page"], tuple(crops[0]["box"]), fig_dir / "sharp.png") \
        if len(crops) == 1 and "box" in crops[0] else None
    chosen = choose(reply, crops, picture, base, fig_dir, data_dir, theme, forced, sharp)
    routes_s = time.perf_counter() - routed
    if chosen.spec is not None:
        (fig_dir / "spec.json").write_text(chosen.spec.model_dump_json(indent=2), encoding="utf-8")
    if chosen.device_spec is not None and chosen.device_route != chosen.route:
        (fig_dir / "device-spec.json").write_text(chosen.device_spec.model_dump_json(indent=2), encoding="utf-8")
    return f.model_copy(update={
        "stage": "checks", "ok": bool(chosen.results.get("web")) and chosen.results["web"].ok,
        "device_route": chosen.device_route, "device_status": chosen.device_status if chosen.results else None,
        "kind": chosen.spec.figure.kind if chosen.spec else "", "results": chosen.results,
        "spec": chosen.spec.model_dump(mode="json") if chosen.spec else {}, "decision": reply.decision,
        "decision_why": reply.why, "route": chosen.route, "reviewer_route": forced, "attempts": chosen.attempts,
        "model": model, "timings": {
            "model": model.get("seconds", 0.0), "picture": round(picture_s, 3), "routes": round(routes_s, 3),
            "total": round(model.get("seconds", 0.0) + time.perf_counter() - started, 3),
        },
    })
