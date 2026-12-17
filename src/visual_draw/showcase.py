"""The showcase: one page for the team, showing every kind of visual this pipeline makes, each beside the textbook's
original, on the web and on the device. Built from ``specs/showcase/items.json`` and the textbook PDFs, with no model
call: drawn figures come from hand-written specs, and for a picture code decides, exactly as a run does, whether to cut
it out or keep it (``cutout.feasible``).
"""

from __future__ import annotations

import io
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2

from visual_draw.draw.cutout import feasible
from visual_draw.draw.pipeline import TargetName, draw
from visual_draw.draw.spec import Crop, Cutout, SceneSpec, Source
from visual_draw.results import save_drawn
from visual_draw.theme import load_theme

SPECS_DIR = Path(__file__).resolve().parents[2] / "specs"
ITEMS = SPECS_DIR / "showcase" / "items.json"
TARGETS: tuple[TargetName, ...] = ("web", "device")

KINDS = [
    {
        "kind": "sequence", "name": "Sequence", "route": "draw",
        "how": "The model names the shapes from a library (polygons, dot patterns, cubes…) and their labels. Code draws "
               "every shape exactly and lays the row out for each screen, keeping labels readable.",
        "when": "Number patterns, growing shapes, anything that is a row of mathematical shapes.",
        "cost": "Under a second per screen. No browser, no model at drawing time.",
    },
    {
        "kind": "panels", "name": "Panels", "route": "draw",
        "how": "Several sequences printed together, one labelled band each. When they cannot all be read on a small "
               "screen, each panel becomes its own picture (\"2 of 5\").",
        "when": "Tables of examples, sets of related patterns.",
        "cost": "Under a second per page.",
    },
    {
        "kind": "structure", "name": "Flowchart", "route": "draw",
        "how": "The model lists the boxes, their exact text and the arrows. ELK lays it out, and turns it sideways on "
               "the device when that keeps the text bigger.",
        "when": "Flowcharts, decision trees, cycles: boxes joined by arrows.",
        "cost": "About 1.5–2 s per screen, on one core.",
    },
    {
        "kind": "diagram", "name": "Labelled diagram", "route": "draw",
        "how": "A simple line drawing made of shapes, with labels pointing at its parts. Labels sit in a column beside "
               "the drawing, each at its point's height; only when that column would touch the drawing or another "
               "label does Penrose place them.",
        "when": "Simple labelled drawings (a kite, a labelled triangle).",
        "cost": "Under 2 s per screen, on one core; 10–30 s when Penrose is needed.",
    },
    {
        "kind": "cutout", "name": "Cutout", "route": "cutout",
        "how": "The illustration is cut out of its page (background and watermark removed), repainted in the theme's "
               "colours with its shading kept, and traced into clean flat shapes. Our own labels can point at it.",
        "when": "Illustrations of objects or people on a plain page.",
        "cost": "Traced once per figure, under 3 s per screen in all, on one core. No model.",
    },
    {
        "kind": "crop", "name": "Textbook picture", "route": "crop",
        "how": "The textbook's own picture, trimmed and fitted to each screen. Nothing is redrawn.",
        "when": "Photos, landscapes and busy scenes that cannot be cut out cleanly.",
        "cost": "Under 0.3 s on the device, about 2 s on the web.",
    },
]


def _crop_image(pdf_dir: Path, source: Source, out: Path) -> bool:
    pdf = pdf_dir / source.pdf
    if not pdf.is_file():
        return False
    page = pypdfium2.PdfDocument(pdf)[source.pdf_page - 1].render(scale=2).to_pil()
    left, top, right, bottom = source.crop
    w, h = page.size
    page.crop((round(left * w), round(top * h), round(right * w), round(bottom * h))).save(out)
    return True


def _spec_for(item: dict, pdf_dir: Path, out_dir: Path) -> tuple[SceneSpec, str, Path | None]:
    """The item's spec, why it takes its route, and its textbook picture."""
    if "spec" in item:
        spec = SceneSpec.model_validate_json((SPECS_DIR / item["spec"]).read_text(encoding="utf-8"))
        picture = out_dir / "textbook.png"
        return spec, "drawn from a hand-written spec", picture if _crop_image(pdf_dir, spec.source, picture) else None
    source = Source.model_validate(item["source"])
    picture = out_dir / "textbook.png"
    if not _crop_image(pdf_dir, source, picture):
        raise FileNotFoundError(f"{source.pdf} is not in {pdf_dir}")
    check = feasible(picture.read_bytes())
    if check.ok:
        figure = Cutout(image=str(picture), callouts=tuple(item.get("callouts", ())))
    else:
        figure = Crop(image=str(picture))
    spec = SceneSpec(id=item["id"], title=item["title"], figure=figure, source=source)
    return spec, ("cut out: " if check.ok else "kept as the textbook picture: ") + check.reason, picture


def build_showcase(pdf_dir: Path, data_dir: Path) -> dict:
    theme = load_theme()
    root = data_dir / "showcase"
    items = []
    for item in json.loads(ITEMS.read_text(encoding="utf-8")):
        name = item.get("id") or Path(item["spec"]).stem
        out_dir = root / name
        out_dir.mkdir(parents=True, exist_ok=True)
        spec, why, picture = _spec_for(item, pdf_dir, out_dir)
        results, timings = {}, {}
        for target in TARGETS:
            started = time.perf_counter()
            drawn = draw(spec, target, theme)
            timings[target] = round((time.perf_counter() - started) * 1000)
            results[target] = save_drawn(drawn, out_dir, data_dir).model_dump()
        items.append({
            "id": name, "kind": spec.figure.kind, "subject": item["subject"], "title": spec.title,
            "source": f"{spec.source.book}, PDF page {spec.source.pdf_page}", "why": why,
            "textbook": str(picture.relative_to(data_dir)) if picture else None,
            "results": results, "ms": timings, "ok": all(r["ok"] for r in results.values()),
            "spec": spec.model_dump(mode="json") if spec.figure.kind not in ("cutout", "crop") else None,
        })
    showcase = {"built_at": datetime.now(UTC).isoformat(), "theme": theme.version, "kinds": KINDS, "items": items}
    (root / "showcase.json").write_text(json.dumps(showcase, indent=1), encoding="utf-8")
    return showcase


def load_showcase(data_dir: Path) -> dict | None:
    path = data_dir / "showcase" / "showcase.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
