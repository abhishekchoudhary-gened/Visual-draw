# Stage 1 findings: the renderer spike (2026-12-14)

Five real figures from NCERT Ganita Prakash Grade 6, Chapter 1 (regular polygons, complete graphs, triangular
numbers, odd numbers making a square, powers of 2), hand-written as scene specs (`specs/spike/`), drawn on both screens
with two layout engines. Stage 2 replaced the spike command with `vd examples`; these specs live on in `specs/examples`.

## Verdict: go

| Question | Answer |
|---|---|
| Does it run without a browser? | Yes. HarfBuzz measures, resvg renders (theme fonts only, system fonts off), Pillow writes the device JPEG. |
| Do the pictures pass the device checks? | 5 of 5, on both screens, with both engines: no text overlap, nothing outside the frame, no shape overlap, text above the minimum. |
| Is it repeatable? | Yes: every figure drawn twice gives identical PNG and JPEG bytes (20 of 20). |
| Is the device JPEG what the board needs? | Yes: baseline, 4:2:0, 320×224 (whole 16 px blocks), about 15 KB. |

The difference from production is that the device picture is **laid out for 320×224**, not shrunk from 1600×1200.
Labels keep their size (13–14 px font) and the shapes get the room that is left.

## Penrose: keep it for free-form diagrams only

- **From a random start it fails.** Penrose's rules are penalties, not guarantees. The polygons came out overlapping
  with labels outside the frame, and items lost their reading order on the web picture.
- **Seeded from the code's grid proposal (`?[x]` start values), it passes**, but costs 0.9–1.7 s per figure per screen,
  against ~0 ms for the grid alone, and does not improve these figures: they are rows of items with captions, which
  plain code lays out exactly.
- To run it under Node it needs an in-memory DOM (jsdom) because its MathJax setup expects `window`, even when no text
  is laid out. No browser runs. Gotchas: `Label` is a reserved word in Substance; one Style property per line.
- **Recommendation:** code layout (grid / flow) by default; Penrose only for figures that need free placement, such as
  callout labels pointing at parts of a diagram, always seeded from a code proposal and always followed by the checks.
  This maths chapter has no such figure, so Penrose still needs a fair test (Stage 2, with a labelled diagram).

## Worth knowing

- **Production's 9 px rule is loose.** It measures the text's line box, and Kalam's line box is about 1.6× its font size.
  So 9 px allows a font of about 5.6 px. Here the smallest device text is a 13 px font (a 20.7 px line box). A stricter
  rule (on font size or x-height) should be agreed before comparing with production.
- **Sequences stay in one row** unless splitting draws them at least about 1.4× bigger (`ROW_KEEP`). Otherwise the
  layout picks the biggest scale and breaks a sequence across rows, which reads worse than the textbook.
- Dots are capped relative to the label size, so they don't turn into blobs on the big picture.

## Not covered yet

- The crayon look (rough.js) is not applied: strokes are clean. That comes with the compiler in Stage 2.
- English only (as agreed). Indic shaping is untested.
- No production pictures yet: the comparison column fills in at Stage 6.
- The spec is a minimal Stage 1 shape (a title, a caption, a row of items). Stage 2 replaces it with the general schema.
