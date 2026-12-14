# Stage 5: the review UI (2026-12-14)

Stages 3 and 4 already put upload, live progress and the four-column comparison in the app. Stage 5 makes a whole
chapter quick to review.

## What is on the Visuals tab now

- **A summary strip** for the run: how many figures were selected, redrawn and kept as pictures, how many pass on both
  screens and how many fail, and which checks fail how often (for example "picture-text ×3").
- **Filters** with counts: All, Redrawn, Kept picture, Passing, Failing, Not selected.
- **Each figure's own flow**: Select → Spec (redrawn as which kind, or picture kept) → each screen's layout → its
  checks, with failures in red. Hover a step for the model's reason or the engine's details.
- **Failure reasons in plain sight**: a failing check's explanation sits under the picture, for example "the picture's
  printed text is about 9.5 px once fitted, minimum 10 px". Before, it was only in a tooltip.
- **A full-size viewer**: click any picture (textbook crop, web, any device page). The arrow keys step through that
  figure's pictures, and Escape closes it. A device picture opens at its real size; "Enlarge 2×" magnifies it with its
  pixels kept sharp, to judge it as a child would see it on the board.
- Works at tablet width: the four columns become two.

## Under the hood

- The single `app.js` is now plain ES modules in `ui/js/` (helpers, flow, visuals, viewer, runs, theme, entry), still
  with no build step.
- The app tells browsers to check for a newer page on every load (`Cache-Control: no-cache`; ETags keep it cheap).
  Without it, a browser kept the old page after an update and asked for a script that no longer exists.

## Still to come

- The production column fills in at Stage 6.
- The textbook column shows the padded crop the model saw. The tight crop a learner sees is the one inside the web and
  device pictures.
