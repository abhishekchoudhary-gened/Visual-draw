"""Stage 6: production's figures beside ours. Works offline on an export made by ``stage6/export_production.py``.

Matching: production records each figure target's crops by hash (``concept.crops[].sha256``), and ``crop_sources``
gives each crop's page and box. One of our figure groups matches a production target when they share a page (counted
from the chapter's first PDF page, as the two PDFs may differ) and their boxes overlap by at least ``MIN_IOU``.

For each of our figures this fills the Production column: production's latest picture for the target (the accepted
one if a partner accepted one), its review state and its device image or the reason it has none. A report
counts where the two pipelines agree and differ.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from visual_draw.runs import FigureResult, Run, load_run, run_dir, save_run

MIN_IOU = 0.3


@dataclass
class Export:
    root: Path
    data: dict

    def image(self, sha: str | None) -> Path | None:
        path = self.root / "objects" / sha if sha else None
        return path if path and path.is_file() else None


def load_export(tar_path: Path, data_dir: Path) -> Export:
    """Unpack an export under ``data/production/<name>`` (once) and read it."""
    root = data_dir / "production" / tar_path.name.removesuffix(".tar.gz")
    if not (root / "export.json").is_file():
        root.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar_path, "r:gz") as tar:
            tar.extractall(root, filter="data")
    return Export(root, json.loads((root / "export.json").read_text(encoding="utf-8")))


def _iou(a: list[int], b: list[int]) -> float:
    """Overlap of two (ymin, xmin, ymax, xmax) boxes on a 0-1000 page, as intersection over union."""
    h = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    w = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = h * w
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


@dataclass
class ProductionFigure:
    target_key: str
    state: str
    """The run target's state: drawn, reused, not_needed, failed, queued."""
    crops: list[tuple[int, list[int]]]
    """Each crop's page, counted from the chapter's first PDF page, and box."""
    candidates: list[dict] = field(default_factory=list)


def production_figures(export: Export, source: dict) -> list[ProductionFigure]:
    first = source["first_pdf_page"]
    crops = {c["crop_sha256"]: (c["page"] - first, c["box"]) for c in export.data["crop_sources"]
             if c["source_id"] == source["source_id"]}
    out = []
    for t in export.data["targets"]:
        if t["source_id"] != source["source_id"]:
            continue
        refs = [c.get("sha256") for c in (t["concept"] or {}).get("crops", [])]
        out.append(ProductionFigure(t["target_key"], t["state"], [crops[r] for r in refs if r in crops]))
    by_key = {f.target_key: f for f in out}
    for c in export.data["candidates"]:
        if c["source_id"] == source["source_id"] and c["target_key"] in by_key:
            by_key[c["target_key"]].candidates.append(c)
    return out


def _best(candidates: list[dict]) -> dict | None:
    """The picture a learner would get: the latest accepted one, else the latest of any state."""
    accepted = [c for c in candidates if c["decision"] == "accept"]
    pool = accepted or candidates
    return max(pool, key=lambda c: c["created_at"]) if pool else None


def _device(export: Export, candidate: dict) -> dict | None:
    source = candidate["code_sha256"] if candidate["origin"] == "drawn" else candidate["image_sha256"]
    rows = [d for d in export.data["device_images"] if d["source_sha256"] == source]
    return max(rows, key=lambda d: d["created_at"]) if rows else None


def compare_run(data_dir: Path, run_id: str, export: Export, source_id: str) -> dict:
    """Fill the run's Production column from ``export`` for production source ``source_id``; return the report."""
    run = load_run(data_dir, run_id)
    source = next(s for s in export.data["sources"] if s["source_id"] == source_id)
    ours_first = run.source.get("first_page") or 1
    groups = {g["id"]: g for g in json.loads((run_dir(data_dir, run_id) / "extract" / "result.json").read_text())["groups"]}
    prod = production_figures(export, source)
    out_dir = run_dir(data_dir, run_id) / "production"
    out_dir.mkdir(exist_ok=True)

    matched: dict[str, ProductionFigure] = {}
    for f in run.figures:
        boxes = [(c["pdf_page"] - ours_first, c["box"]) for c in groups[f.id]["crops"]]
        best, best_iou = None, MIN_IOU
        for p in prod:
            for page, box in p.crops:
                for our_page, our_box in boxes:
                    if page == our_page and (score := _iou(box, our_box)) >= best_iou:
                        best, best_iou = p, score
        if best:
            matched[f.id] = best

    figures = []
    for f in run.figures:
        p = matched.get(f.id)
        figures.append(_with_production(f, p, export, out_dir, data_dir) if p else f.model_copy(update={
            "production_info": {"status": "no production figure here"}}))
    report = _report(run, figures, prod, matched, source, export, _pdf_sha(run, data_dir))
    run = run.model_copy(update={"figures": figures, "production": report})
    save_run(data_dir, run)
    return report


def _with_production(f: FigureResult, p: ProductionFigure, export: Export, out_dir: Path, data_dir: Path) -> FigureResult:
    c = _best(p.candidates)
    info: dict = {"target_key": p.target_key, "target_state": p.state, "candidates": len(p.candidates)}
    path = None
    if c:
        info |= {"origin": c["origin"], "state": c["state"], "decision": c["decision"], "model": c["model"],
                 "title": c["title"], "reasons": c["reason_codes"]}
        if (src := export.image(c["image_sha256"])) is not None:
            dest = out_dir / f"{f.id.replace(':', '-').replace('/', '-')}.png"
            shutil.copyfile(src, dest)
            path = str(dest.relative_to(data_dir))
        d = _device(export, c)
        info["device"] = {"state": d["state"], "problems": d["problems"], "profile": d["profile"]} if d else {"state": "none"}
        if d and d["state"] == "ready" and (src := export.image(d["image_sha256"])) is not None:
            dest = out_dir / f"{f.id.replace(':', '-').replace('/', '-')}-device.jpg"
            shutil.copyfile(src, dest)
            info["device"]["file"] = str(dest.relative_to(data_dir))
    return f.model_copy(update={"production": path, "production_info": info})


def _pdf_sha(run: Run, data_dir: Path) -> str | None:
    """The run's PDF hash; runs made before uploads recorded it are hashed from their saved PDF."""
    if run.source.get("pdf_sha256"):
        return run.source["pdf_sha256"]
    pdf = run_dir(data_dir, run.id) / "source.pdf"
    return hashlib.sha256(pdf.read_bytes()).hexdigest() if pdf.is_file() else None


def _report(run: Run, figures: list[FigureResult], prod, matched, source: dict, export: Export, pdf_sha: str | None) -> dict:
    ours_selected = {f.id for f in figures if f.selected}
    prod_selected = {p.target_key for p in prod if p.state != "not_needed"}
    matched_keys = {p.target_key for p in matched.values()}
    device_ready = lambda f: (f.production_info or {}).get("device", {}).get("state") == "ready"  # noqa: E731
    return {
        "source_id": source["source_id"],
        "same_pdf": source["pdf_sha256"] == pdf_sha,
        "production_figures": len(prod),
        "production_selected": len(prod_selected),
        "ours_selected": len(ours_selected),
        "matched": len(matched),
        "selected_by_both": sum(1 for fid, p in matched.items() if fid in ours_selected and p.target_key in prod_selected),
        "only_production": sorted(prod_selected - matched_keys),
        "only_ours": sorted(fid for fid in ours_selected if fid not in matched),
        "production_device_ready": sum(device_ready(f) for f in figures if f.id in matched),
        "ours_device_pass": sum(1 for f in figures if f.selected and f.results.get("device") and f.results["device"].ok),
        "export_errors": export.data.get("errors", []),
    }
