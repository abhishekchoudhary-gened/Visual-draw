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

### First live run of v4 (2026-12-17, gemini-3.8-flash, 17 calls)

| Chapter | Before (v3 / v2) | v4 | Routes chosen |
|---|---|---|---|
| Ganita Prakash 6, ch 1 (maths) | 7 of 7 pass | 7 of 7 pass | the same: 4 draw, 3 crop |
| Curiosity 6, ch 1 (science) | 7 of 10 pass | 8 of 10 pass | 9 crop, 1 **cutout** (a child at a desk, on a plain page) |

- The model chose `cutout` exactly where it fits: the one figure of an object or person on a plain page. Every
  landscape, scene and multi-picture figure stayed a crop, as it should: forcing cutout on those makes poor pictures.
- No callouts yet: none of these figures has labels pointing at its parts, so how well the model places callout points
  is still untested (a labelled diagram, like the kite in Poorvi 6, unit 5, would test it).
- The ladder did not have to fall back: every draw and the cutout passed first time.
- The two science failures are the same as before: crops whose printed words are too small on the device
  (`picture-text`). Crop is the last route, so the ladder cannot help them; they need a decision (split the picture,
  or accept it).
- Every answer validated first time (no repairs, no retries).

### Callouts, tested on the kite (Poorvi 6, "The Kites", PDF pages 11–20; 24 calls: 19 extraction, 5 spec)

- 11 figures found, 5 selected. The model chose `cutout` for the kite with labelled parts and `crop` for the other four
  (scenes, a poem shape with blanks to write in, a page of shaded kites): right on every one.
- **The model's points are accurate.** All six labels (Nose, Spine, Cover, Kite line, Tail, Reel) were copied exactly,
  and each point, moved from the padded crop to the tight one, lands on the part the textbook's arrow touches.
- **The cutout loses two of the parts they point at.** The kite line is a hair-thin stroke, and the nose's tip is
  white: the tracer drops both, so "Kite line" and "Nose" point at empty page. The checks did not notice: no check yet
  asks whether a callout points at the drawing.
- **The textbook's own arrows leave grey stubs** beside our leaders (Cover, Tail): the printed labels are dropped as
  specks, but their long thin arrow lines survive the tracer.
- Three of the four crops fail `picture-text` (printed words too small on the device), the recurring crop problem.

Fixed (same day), and the kite now passes with every arrow on its part:
- **Thin strokes are kept.** A long line too thin for the tracer's clean-up (the kite's string) is kept and thickened
  so it shows on the device; short ones (specks, stray printed letters) are still dropped.
- **Printed arrows are dropped, only from a labelled picture.** When the cutout has callouts, a grey or black bar
  standing on the page that is solid, or level/upright and straight with a head, is the textbook's own label arrow.
  Without callouts nothing is dropped: the pen refill a child holds up is a straight grey bar too.
- **Callouts snap onto the drawing.** A point within 4% of the picture's longer side of a traced part moves onto its
  edge (the Nose, at the kite's white tip); farther, the new `callout-target` check fails and the ladder falls back to
  the textbook picture.
- Label outlines are built from what is drawn, so a string joining kite and reel does not make one outline of both.
- The check caught the showcase's hand-placed kite points (Nose, Tail off the drawing; 3 of the 6 printed labels): it
  now uses the model's six points.

Cost: v4 is a longer prompt. Input tokens per chapter rose from 50k to 58k (maths, v3 → v4) and from 63k to 87k
(science, v2 → v4); output and thinking tokens barely changed.

### Cheaper model calls

- Each request now starts with what every request shares: the prompt, then the schema (several thousand tokens), then
  the figure's own text and images. Gemini's implicit cache bills a repeated opening at a fraction of the price.
- The first figure of a run is sent alone, so the opening is cached before the other figures (four at a time) arrive.
- `usage.cached_tokens` in each run's `specs.json` shows how much was served from the cache. Measured on the first
  live run: almost nothing (0 of 58k input tokens for maths, 6k of 87k for science). Gemini's implicit cache is
  best-effort and did not pick up the shared opening here; a real saving would need an explicit cached context for the
  prompt and schema, which is a change to the backend's model client.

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
