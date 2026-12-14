"""Bridge into the GenEd backend: extract and select a chapter's figures with production's own code and prompts.

Runs inside the backend's environment (``uv run --project <backend> python bridge/extract_figures.py``), never imported
by Visual-draw. Reads one JSON job on stdin and writes the crops and ``result.json`` into ``out_dir``. Progress goes to
stderr as ``PROGRESS <stage> <done> <total>`` lines.

The chain is ingestion's, unchanged: render pages → the vision model reads each page (``page_structure``) → sections →
figures grouped → the model proposes each group's role (``figure_role``). Two crops per figure: production's reference
crop (what a model is shown) and a tight one (what a learner is shown when the picture is kept). What it leaves out: question extraction, so figures that production would link to a
printed question are classified by the model here like any other.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
from PIL import Image

from gened_ingestion import prompts
from gened_ingestion.pipeline import figures, pages, render, sections
from gened_ingestion.sources import ChapterSource
from gened_ingestion.store import Store
from gened_llm import GeminiClient, ModelKind, Usage, model_spec

RENDER_WIDTH_PX = 1250
"""The worker's default (``RAG_RENDER_WIDTH_PX``)."""
REQUEST_TIMEOUT_S = 120


TIGHT_PAD = 0.02
"""The crop shown to a learner: the reader's box plus this share of its size each side. Production's reference crop
pads far more (a quarter of the height), which helps a model see the figure but pulls in lines of the page's text."""


def _tight_box(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    ymin, xmin, ymax, xmax = box
    dy, dx = round((ymax - ymin) * TIGHT_PAD), round((xmax - xmin) * TIGHT_PAD)
    return max(0, ymin - dy), max(0, xmin - dx), min(1000, ymax + dy), min(1000, xmax + dx)


def progress(stage: str, done: int, total: int) -> None:
    print(f"PROGRESS {stage} {done} {total}", file=sys.stderr, flush=True)


def main() -> None:
    job = json.loads(sys.stdin.read())
    pdf_path, out_dir = Path(job["pdf"]), Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_bytes = pdf_path.read_bytes()
    document = pdfium.PdfDocument(pdf_bytes)
    last = job["chapter"].get("last_pdf_page") or len(document)
    chapter = ChapterSource(
        ordinal=job["chapter"]["ordinal"], title=job["chapter"]["title"],
        first_pdf_page=job["chapter"].get("first_pdf_page") or 1, last_pdf_page=last,
    )
    book = job["book"]
    manifest = SimpleNamespace(  # what render, sections and ids read of a source manifest, and nothing more
        chapter=chapter, pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(), board=book["board"],
        publisher=book["publisher"], subject=job["subject"], grade=job["grade"], book_title=book["title"],
    )
    store = Store(Path(job["cache_dir"]))
    client = GeminiClient(model_spec(job["model"], ModelKind.GENERATION), job["project"], REQUEST_TIMEOUT_S, job["location"])
    fallback = (
        GeminiClient(model_spec(job["key_model"], ModelKind.GENERATION), job["project"], REQUEST_TIMEOUT_S, job["location"])
        if job.get("key_model") else None
    )
    used = prompts.for_run(job["subject"], "w2_compliant", job["grade"])
    usage = Usage()

    progress("render", 0, len(chapter.pdf_pages))
    rendered = render.render_pages(document, manifest, store, RENDER_WIDTH_PX)
    progress("read_pages", 0, len(rendered))
    unreadable: list[int] = []
    readings = pages.read_pages(
        rendered, store, client, usage, used["page_structure"], lambda n: progress("read_pages", n, len(rendered)),
        unreadable, fallback,
    )
    drafts = sections.build_sections(manifest, "visual-draw", readings)
    by_page = {p.pdf_page: p for p in rendered}

    groups_out = []
    progress("select", 0, len(drafts))
    for done, section in enumerate(drafts, start=1):
        groups = figures._group(section)  # noqa: SLF001 - the bridge reuses ingestion's own grouping
        roles = figures._propose_roles(  # noqa: SLF001 - and its own role proposal
            section, groups, list(range(len(groups))), store, client, usage, used["figure_role"]
        )
        for gi, group in enumerate(groups):
            crops = []
            for fi, fig in enumerate(group.figures):
                png, w, h = figures._crop_png(by_page[fig.page], figures._reference_box(fig.box), store)  # noqa: SLF001
                name = f"{section.key.replace('/', '_')}-g{gi}-f{fi}.png"
                Image.open(io.BytesIO(png)).save(out_dir / name)
                tight, _, _ = figures._crop_png(by_page[fig.page], _tight_box(fig.box), store)  # noqa: SLF001
                Image.open(io.BytesIO(tight)).save(out_dir / name.replace(".png", "-tight.png"))
                crops.append({"file": name, "tight_file": name.replace(".png", "-tight.png"), "pdf_page": fig.page,
                              "box": list(fig.box), "width": w, "height": h,
                              "printed_text": fig.printed_text, "description": fig.description})
            role = roles.get(gi)
            groups_out.append({
                "id": f"{section.key}:g{gi}",
                "section": section.key,
                "section_title": section.title,
                "role": role.role if role else None,
                "reason": role.reason if role else None,
                "alt_text": list(role.crop_alt_text) if role else [],
                "neighbouring_text": figures._neighbouring_text(section, group.after_chunk_ref),  # noqa: SLF001
                "crops": crops,
            })
        progress("select", done, len(drafts))

    (out_dir / "result.json").write_text(json.dumps({
        "model": client.model_id,
        "fallback_model": fallback.model_id if fallback else None,
        "prompts": {step: used[step].name for step in ("page_structure", "figure_role")},
        "pages": len(rendered),
        "unreadable_pages": unreadable,
        "usage": usage.as_record(),
        "groups": groups_out,
    }), encoding="utf-8")


if __name__ == "__main__":
    main()
