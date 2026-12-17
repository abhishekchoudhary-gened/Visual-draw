// Penrose layout task. Takes one job:
//   { "domain": "...", "substance": "...", "style": "...", "variation": "seed" }
// and answers with the optimised shapes:
//   { "ok": true, "shapes": [{ "name": "`I1`.box", "kind": "Rectangle", "x": .., "y": .., "w": .., "h": .. }], "steps": n }
// Coordinates are converted to SVG's: origin top-left, y down. Only Rectangles move (a label's measured box): what is
// drawn is drawn by Python afterwards, so Penrose never needs to measure text.

// Penrose's compile sets up MathJax for its own label shapes, which expects a browser window even when, as here, no
// text is laid out. An in-memory DOM satisfies it; no browser runs and nothing is measured with it.
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>");
Object.assign(globalThis, { window: dom.window, document: dom.window.document, DOMParser: dom.window.DOMParser });

const { compile, optimize, showError } = await import("@penrose/core");

const num = (v) => (typeof v === "number" ? v : v?.contents ?? v);

export const run = async (job) => {
  const compiled = await compile({ ...job, excludeWarnings: [] });
  if (compiled.isErr()) {
    return { ok: false, error: showError(compiled.error) };
  }
  const done = optimize(compiled.value);
  if (done.isErr()) {
    return { ok: false, error: showError(done.error) };
  }
  const state = done.value;
  const [cw, ch] = state.canvas.size;
  // Only the movable boxes come back (Rectangles); fixed obstacles (polygons, polylines, circles) stay where given.
  const shapes = state.computeShapes(state.varyingValues).filter((s) => s.shapeType === "Rectangle").map((s) => {
    const [cx, cy] = s.center.contents.map(num);
    const w = num(s.width.contents), h = num(s.height.contents);
    return { name: s.name.contents, kind: s.shapeType, x: cx - w / 2 + cw / 2, y: ch / 2 - cy - h / 2, w, h };
  });
  return { ok: true, shapes };
};
