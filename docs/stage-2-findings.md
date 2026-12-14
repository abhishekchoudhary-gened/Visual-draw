# Stage 2 findings: scene spec v1 and the compiler (2026-12-14)

One schema (`src/visual_draw/draw/spec.py`, JSON Schema in `schema/scene-spec.v1.json`), one compiler that routes each
figure kind to its layout engine, one renderer, and one set of checks for every kind. Reproduce:
`uv run vd examples --pdf-dir ~/Desktop/backend/.data/sources`, then the app's Visuals tab.

## Result: 7 of 7 real figures pass on both screens

| Figure (textbook) | Kind | Layout | Web | Device |
|---|---|---|---|---|
| Regular polygons, complete graphs, triangular numbers, odd-number square, powers of 2 (Ganita Prakash 6, ch 1) | sequence | code grid | pass | pass |
| "Analyse the flowchart" (Curiosity 6, ch 2, p32) | structure | ELK, layered | pass (top to bottom) | pass (turned left to right) |
| Parts of a kite (Poorvi 6, unit 5, p146) | diagram | parts as given, Penrose places 6 callouts | pass | pass |

The checks are: text-bounds, text-overlap, block-overlap, text-size, text-on-drawing, leader-crossing and repeatable
(identical bytes when drawn twice). All of them pass everywhere.

## What the spec holds, and what it can't

- **Three kinds.** A `sequence` is items in reading order, each a library shape with a label. A `structure` is nodes
  and edges. A `diagram` is parts (polygons, paths, curves, circles, rects) with callouts pointing at points on them.
- **No sizes, positions on the screen, fonts or colours.** Colours are roles, and unknown fields are refused. A diagram's
  part geometry is in its own units, because the shape of a kite is content. Where it lands and how big it is are
  layout's decision.
- Edges and callouts must name nodes and parts that exist. A dangling reference is refused.

## Layout findings

- **Penrose earns its place on the kite.** Each label moves freely. It must not touch the drawing: polygons, lines and
  curves are exact obstacles, not bounding boxes. It must not touch another label, and it is pulled towards the point
  its arrow targets (`nearPt`). That is placement the code grid cannot do. **The cost is 5–8 s per screen.** A kite
  takes about 11–17 s in all, because the pipeline draws twice to prove it repeats. That is fine offline, at ingestion
  time; not per lesson.
- **ELK fits the flowchart to each screen by turning it.** Top to bottom on the web, left to right on the device. It
  tries both directions and three text-wrap widths and keeps whichever draws biggest. Edge labels ("Yes", "No") are
  placed after layout, beside a clear run of their own arrow. Handed to ELK, each label became a layer of its own and
  nearly doubled the chart's height.
- **The crayon look comes from rough.js** (Node, no DOM), with a fixed seed per shape. The web picture uses hachure fills
  and more wobble. The device uses solid fills and little wobble, so a 320 px picture stays crisp.

## The text-size rule had to change

A device flowchart shrunk to fit had a 7 px font and still **passed** production's rule (a line box of at least 9 px):
Kalam's line box is about 1.6× its font size. The theme now also sets a **font-size floor** (device 10 px, web 28 px),
and `text-size` fails on either rule. With it, ELK had to find the turned layout, which is readable at 11.3 px. The
same loophole is worth closing in production.

## New checks

- `text-on-drawing`: the picture is rendered once without text, then the share of dark ink under each text box is
  measured. It caught "No" sitting on a bend of its own arrow. A node's pale fill is not ink.
- `leader-crossing`: a callout's arrow running through another label.

## Not covered yet

- **Charts (Vega-Lite):** none of the local chapters has a chart, only tables. It will be added when a real one comes
  in; no data is invented for it.
- Penrose's speed. If it matters, the obvious levers are fewer curve samples and fewer obstacles: only the parts near
  the labels.
- English only. Production pictures arrive at Stage 6.
