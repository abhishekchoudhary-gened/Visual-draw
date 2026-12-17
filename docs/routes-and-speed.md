# Routes and speed (2026-12-17)

## Routes: who decides how a figure is shown

Every selected figure takes one of three routes:

| Route | What the learner sees |
|---|---|
| `draw` | redrawn from the model's scene spec (sequence, structure, diagram, panels) |
| `cutout` | the illustration cut out of its page, repainted in the theme's colours, with our own labels |
| `crop` | the textbook's own picture, trimmed and fitted |

1. **The model chooses** (prompt `scene_spec_v4`, one call per figure, as before). New in v4: `cutout` for drawn
   illustrations on a plain page, with the textbook's labels as callouts at the point each arrow touches (fractions of
   the picture the model saw; code moves them to the tight crop, `boxes.move_point`, and drops any that fall outside).
2. **Code checks and falls back** (`routes.py`), with no further model call:

   ```
   draw   → try draw → fails a check → try cutout (only if feasible) → crop
   cutout → try cutout (only if feasible) → crop
   crop   → crop
   ```

   The first route that passes every check on both screens is kept. If none does, the crop is kept with its failing
   checks shown: a figure always has a picture. Each figure records `decision` (the model's), `route` (the one used)
   and `attempts` (every route tried and why it passed or failed). A cutout reached by falling back has no callouts.
3. **A reviewer can choose instead** (the route picker in the Visuals tab, `POST /api/runs/{run}/figures/{figure}/route`).
   That route alone is tried, with no fallback and no feasibility gate, so the reviewer sees how it really fares. It is
   kept in `overrides.json` beside the run and applies to every later draw; "Model's choice" removes it. A switch to
   `draw` when the model wrote no spec is refused (it needs a model call), never made silently.

Not done: the model has not yet been called with v4 (no Vertex calls until approved), so how often it chooses
`cutout`, and how good its callout points are, is still unmeasured.

### Cheaper model calls

- Each request now starts with what every request shares: the prompt, then the schema (several thousand tokens), then
  the figure's own text and images. Gemini's implicit cache bills a repeated opening at a fraction of the price.
- The first figure of a run is sent alone, so the opening is cached before the other figures (four at a time) arrive.
- `usage.cached_tokens` in each run's `specs.json` shows how much was served from the cache. Not yet measured.

## Speed: what changed, measured

Same laptop (i5-1335U, balanced power mode), same figures, drawn on both screens.

| Figure | Before (device / web) | After (device / web) | What did it |
|---|---|---|---|
| Kite, labelled diagram | 31 s / 28 s, up to 9 cores, 550 MB | 0.1 s / 1.9 s, 1 core | labels beside the drawing, no solver |
| Plant flowchart (ELK) | 11 s / 13 s | 1.5 s / 2.2 s | one Node worker instead of 6 Node starts |
| Kite cutout | 6.4 s / 9.2 s | 0.8 s / 2.1 s | labels beside, trace once |
| Cutouts (4 others) | 2–3.6 cores in bursts | 1 core | OpenCV held to one thread |
| Textbook crops, web | 5–8 s | 1.4–2 s | fast PNG compression for the in-between picture, one draw |

Peak memory of the whole process tree: about 550 MB before, about 240 MB after.

1. **Labels without a solver.** Code already proposed a column of labels beside the drawing, each at its point's
   height. It now spaces them by the same clearance Penrose enforces, and when that proposal keeps every rule (inside
   the frame, clear of every part, the title and each other) it is the layout. Penrose runs only when it does not:
   too many labels for the column, or a drawing that leaves no room beside it. Penrose took 10–30 s and several cores
   for one figure; most labelled figures now need none of it.
2. **One Node worker** (`layout/worker.mjs`): ELK, Penrose and rough.js are tasks of one long-lived process, one JSON
   job per line. Node and its libraries load once, not once per call. It runs with `--single-threaded` (one core), a
   chapter run stops it at the end to give its memory back, and a crash or a 60 s silence restarts it.
3. **OpenCV on one thread.** The tracer used every core for a few hundred milliseconds; one is enough.
4. **Trace once.** A cutout is traced once and shared by both screens and every draw of it.
5. **Draw once in chapter runs.** The second draw that proves the output repeats now runs in tests, examples and the
   showcase only; the code is proven to repeat, so a chapter run does not pay for it twice.

Still slowest: multi-page panels on the web (about 5 s per screen for five pages) and textbook crops on the web
(about 2 s), both spent in resvg rendering big pictures.
