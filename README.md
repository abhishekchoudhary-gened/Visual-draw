# Visual-draw

An experiment, not a product decision. Can teaching pictures be drawn from a **scene spec** (what to show, never
where), with code laying them out separately for each screen, so they also work on the 320×224 touch device?

Today's pipeline has the model write drawing code with fixed pixel positions on a 1600×1200 page. Shrunk for the
device, labels collide or become too small, so most drawn pictures get no device image. This repo tries the
alternative and compares it with production on a real chapter.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Python 3.13 and Node 22. Once:

```bash
cd layout && npm ci && cd ..
```

Draw the example specs (`specs/examples`, real textbook figures). Each spec names its PDF; give the folder that holds
them. The PDFs stay where they are; nothing from them is copied into git:

```bash
uv run vd examples --pdf-dir ~/Desktop/backend/.data/sources
```

Start the app, then open http://127.0.0.1:8765. On the Run tab, upload a chapter PDF: extraction and selection run
with the backend's own code and prompts (`bridge/extract_figures.py`, run inside `~/Desktop/backend`'s environment) and
Gemini on Vertex, with your own `gcloud auth application-default login`. Models, project and the backend's folder can be
changed with `VD_MODEL`, `VD_KEY_MODEL`, `VD_SPEC_MODEL`, `VD_GCP_PROJECT`, `VD_GCP_LOCATION` and `VD_BACKEND_DIR`.
After selection, the model writes each figure's scene spec (`bridge/write_specs.py`, prompt
`src/visual_draw/prompts/scene_spec_v3.md`) and every figure is drawn and checked; `uv run vd draw <run id>` does this
for a run that stopped at selection.

```bash
uv run vd serve
```

Build the **Showcase** tab (every kind of visual from maths, science and English, beside the textbook; no model call):

```bash
uv run vd showcase --pdf-dir ~/Desktop/backend/.data/sources
```

Tests: `uv run pytest`.

## The pipeline

`Upload → Extract → Select → Scene spec → Validate → Measure text → Layout → Render → Device export → Checks`

Only **Select** and **Scene spec** call a model (Gemini on Vertex). Everything after the spec is deterministic code,
with no browser: the same spec always gives the same pixels.

| Step | Tool |
|---|---|
| Spec | Scene spec v1 (`src/visual_draw/draw/spec.py`; JSON Schema in `schema/`, refreshed by `uv run vd schema`) |
| Measure text | HarfBuzz (`uharfbuzz`) with the theme's font file |
| Layout | By kind: `sequence` code grid; `structure` ELK; `diagram` parts as given, labels in columns beside the drawing, Penrose only when they do not fit; `panels` one band each, or one page each when they do not fit; `text_box` printed sentences set again at the largest size that fits; `mind_map` boxes in a ring, in columns either side or in a grid around a centre (words, or the figure's picture cut out), over pages when its words cannot fit one screen; `cards` each picture cut out and inked in a card with its printed label; `cutout` the picture (a sharp copy rendered from the PDF) traced into exact shapes where it has them (rectangles, polygons, circles), painted in a palette of about 500 swatches, inked, and checked against the picture (`likeness`: else the crop); `crop` the textbook picture, fitted |
| Crayon look | rough.js, seeded. ELK, Penrose and rough.js run in one long-lived Node worker (`layout/worker.mjs`), single-threaded |
| Render | resvg (`resvg-py`), theme fonts only, system fonts off |
| Device export | Pillow: baseline JPEG, 4:2:0, whole 16 px blocks |

| Fixed by code (`src/visual_draw/theme/theme.json`) | |
|---|---|
| Font | Kalam (same as production, OFL licence), shipped in the repo |
| Colours | Roles only (`ink`, `a`–`d`, `highlight`, `good`, `bad`); a spec never names a colour |
| Sizes | One profile per screen: web 1600×1200, device 320×224 (whole 16 px blocks, smallest font 10 px) |
| Randomness | One seed for every layout and rough stroke |

## Stages of this experiment

| Stage | What | Status |
|---|---|---|
| 0 | Skeleton, theme, empty UI | done |
| 1 | Renderer spike: 5 hand-written specs through Penrose and resvg, both screens (go/no-go) | done: **go**, see [findings](docs/stage-1-findings.md) |
| 2 | Spec schema and compiler (Penrose, Vega-Lite, ELK/D2) | done: 7 of 7 real figures pass, see [findings](docs/stage-2-findings.md); Vega-Lite waits for a real chart |
| 3 | PDF upload, figure extraction (the backend's own code), selection | done: upload, live progress, roles; see [findings](docs/stage-3-findings.md) |
| 4 | The model writes the spec | done: draw or keep the textbook picture; see [findings](docs/stage-4-findings.md); multi-panel figures: [findings](docs/stage-4b-panels-findings.md) |
| 5 | UI: run progress and side-by-side pictures | done: summary, filters, per-figure flow, failure reasons, full-size viewer; see [notes](docs/stage-5-findings.md) |
| 6 | Comparison with production and a report | part 1: export script and offline comparison; the export needs production access we do not have |
| Routes | The model chooses draw, cutout or crop; code falls back draw → cutout → crop; a reviewer can choose instead | done: prompt `scene_spec_v5` (draw, then cutout; crop last), `routes.py`, route picker in the Visuals tab; see [notes](docs/routes-and-speed.md) |
| Speed | One Node worker, one core, no solver unless needed | done: see [notes](docs/routes-and-speed.md) |

## Rules

- No textbook PDFs, run outputs or credentials in git (`data/` is ignored). Uploads stay on your disk.
- Nothing invents curriculum content: every picture is a redraw of a figure the textbook prints.
