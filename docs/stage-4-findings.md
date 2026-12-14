# Stage 4 findings: the model writes the scene spec (2026-12-14)

For each selected figure, `gemini-3.8-flash` (through the backend's own `gened_llm.structured`, schema-checked with its
repair loop) either writes a scene spec or decides to keep the textbook's own picture. Code then draws, checks and saves
it on both screens. A new run does this automatically after selection. A run that stopped at Select gets a "Draw the
selected figures" button, or `uv run vd draw <run id>`.

## The decision: draw or crop

The prompt (`src/visual_draw/prompts/scene_spec_v2.md`) asks the model to draw only what one figure kind describes
exactly, and to keep the textbook's picture for everything else: photos, people, scenes, objects, maps, art, and
anything it cannot see clearly. When in doubt, it keeps the picture. Labels are the textbook's words, copied; nothing
is added, and exercises are never completed.

A kept picture is a new figure kind, `crop`: trimmed of its plain margin, fitted to each screen (never enlarged past
1.5×), and checked by `picture-text`. That check estimates whether printed words inside the picture stay at or above
the screen's minimum font once shrunk. It assumes 9 pt type on a page rendered 1250 px wide.

## Results

| Chapter | Selected | Drawn from a spec | Kept as crop | Pass on both screens | Spec calls / tokens in |
|---|---|---|---|---|---|
| Ganita Prakash 6, ch 1 (maths) | 7 | 2 (powers of 2, odd-number square) | 5 | 5 | 7 / 41k |
| Curiosity 6, ch 1 (science) | 10 | 0 | 10 | 7 | 10 / 63k |

- **The two maths figures the model drew match the specs written by hand in Stage 1** (same shapes, counts, labels and
  colours), and they pass every check.
- **The model chose well.** It kept the matchstick patterns, hexagonal dots, the cube and the dot-grid exercise as
  pictures, because none is a library shape. In science it kept every photo and illustration of people and scenes,
  because none can be described as shapes.
- **Every failure is `picture-text`, and correctly so.** Table 3 (shape sequences) is a whole table of small figures
  and labels; as a picture its text cannot be read on either screen. "A Desert / A Coast", "An underwater view of an
  Ocean / A Galaxy" and "A mountainous region" have printed captions that become too small on the device. The titles
  already carry those words.

## What changed along the way

- **Gemini's structured output refused the full spec schema** (400 INVALID_ARGUMENT: nested unions and point pairs).
  The model now fills a flat object whose `figure` is a JSON string. It is parsed against the full schema, and a
  mismatch goes back to the model with the errors.
- **Crops shown to a learner are tight** (the reader's box plus 2%). Production's reference crop pads by a quarter of
  the figure's height, which helps a model see it but pulled in cut-off lines of the page's text. The model is still
  shown the padded one.
- **Titles (prompt v2):** v1 often used a whole question or a lead-in ("Here is how it can be done:") as the title. v2
  asks for the figure's printed title, or the name the text gives it ("Powers of 2", "Hexagonal numbers"). v1 stays
  on disk.

## Gaps

- **A figure made of several small figures (Table 3)** needs a spec that holds more than one sequence, such as panels
  of figures. This is the main thing standing between the maths chapter and a full redraw.
- Tight crops depend on the reader's box: one still holds a stray word of text, and one clips the matchsticks at its
  edges.
- `picture-text` is an estimate (fixed type size), not a measurement of the text in the picture.
- Production's own pictures for these chapters are still to come (Stage 6).
