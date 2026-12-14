"""Where everything goes on one target (web or device), decided by code and a constraint solver, never by a model.

1. Code fixes the frame: the title band at the top, the caption band at the bottom (wrapped to the width).
2. Code makes the discrete choice: how many rows the items go in, and the largest scale at which they and their
   labels fit. A grid is the starting proposal.
3. Penrose turns it into final positions under hard rules: every box inside the frame, no two boxes overlapping, each
   label under its own item, items in reading order. The proposal is only a preference (``encourage``); the rules are
   ``ensure``. One fixed seed: the same spec and target always give the same layout.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from visual_draw.draw.measure import TextBox, measure
from visual_draw.draw.shapes import Geometry, geometry
from visual_draw.draw.spec import FigureSpec
from visual_draw.theme import Target, Theme

LAYOUT_DIR = Path(__file__).resolve().parents[3] / "layout"
PENROSE_TIMEOUT_S = 60
ROW_KEEP = 0.7
"""A row is split only when that draws the items more than 1/0.7 ≈ 1.4 times bigger."""


class LayoutError(RuntimeError):
    """Penrose refused the program or could not satisfy it."""


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


@dataclass(frozen=True)
class PlacedText:
    box: Box
    text: TextBox
    role: str
    """title, label, small or caption."""


@dataclass(frozen=True)
class PlacedItem:
    box: Box
    geo: Geometry
    scale: float
    """Pixels per shape unit."""


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    items: tuple[PlacedItem, ...]
    texts: tuple[PlacedText, ...]
    rows: int
    solver_ms: float


def _wrap(text: str, size: float, max_w: float) -> list[TextBox]:
    lines: list[str] = []
    for word in text.split():
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and measure(trial, size).width <= max_w:
            lines[-1] = trial
        else:
            lines.append(word)
    return [measure(line, size) for line in lines]


def _rows(n: int, r: int) -> list[range]:
    """n items in r rows, in reading order, the earlier rows never shorter."""
    per, extra = divmod(n, r)
    out, start = [], 0
    for i in range(r):
        k = per + (1 if i < extra else 0)
        out.append(range(start, start + k))
        start += k
    return out


def _fit(sizes, labels, rows, area_w, area_h, gap_x, gap_y, gap_label) -> float:
    """The largest scale (px per unit) at which ``rows`` fit the area, or 0."""

    def fits(s: float) -> bool:
        total_h = 0.0
        for row in rows:
            width = sum(max(sizes[i][0] * s, labels[i].width if labels[i] else 0) for i in row) + gap_x * (len(row) - 1)
            if width > area_w:
                return False
            lab = max((labels[i].height + gap_label for i in row if labels[i]), default=0)
            total_h += max(sizes[i][1] * s for i in row) + lab
        return total_h + gap_y * (len(rows) - 1) <= area_h

    lo, hi = 0.0, max(area_w, area_h)
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid)
    return lo


def _penrose(job: dict) -> list[dict]:
    done = subprocess.run(
        ["node", "penrose.mjs"], input=json.dumps(job), capture_output=True, text=True, cwd=LAYOUT_DIR,
        timeout=PENROSE_TIMEOUT_S, check=False,
    )
    try:
        out = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise LayoutError(f"layout worker crashed: {done.stderr[-500:]}") from exc
    if not out["ok"]:
        raise LayoutError(out["error"])
    return out["shapes"]


Engine = Literal["grid", "penrose"]


def layout(spec: FigureSpec, target: Target, theme: Theme, engine: Engine = "grid") -> Layout:
    """``grid``: the code's proposal is the layout. ``penrose``: the proposal is Penrose's starting point and
    preference, and the solver enforces the rules."""
    W, H, m = target.width, target.height, target.margin
    t = target.text_px
    gap = max(t["small"] * 0.6, 4)

    title = measure(spec.title, t["title"], "bold")
    texts = [PlacedText(Box((W - title.width) / 2, m, title.width, title.height), title, "title")]
    top = m + title.height + gap
    bottom = H - m
    if spec.caption:
        lines = _wrap(spec.caption, t["caption"], W - 2 * m)
        for line in reversed(lines):
            bottom -= line.height
            texts.append(PlacedText(Box((W - line.width) / 2, bottom, line.width, line.height), line, "caption"))
        bottom -= gap

    geos = [geometry(item.shape) for item in spec.items]
    sizes = [g.size() for g in geos]
    if not spec.same_scale:
        sizes = [(w / max(w, h), h / max(w, h)) for w, h in sizes]
    labels = [measure(it.label, t["label"]) if it.label else None for it in spec.items]
    area_w, area_h = W - 2 * m, bottom - top
    gap_x, gap_y, gap_label = gap * 1.5, gap, gap * 0.5

    n = len(spec.items)
    fits = [_fit(sizes, labels, _rows(n, r), area_w, area_h, gap_x, gap_y, gap_label) for r in range(1, n + 1)]
    # A sequence reads best in one row: take the fewest rows that still draw it at least ROW_KEEP of the best size.
    r = next(r for r in range(1, n + 1) if fits[r - 1] >= ROW_KEEP * max(fits))
    scale, rows = fits[r - 1], _rows(n, r)
    if scale <= 0:
        raise LayoutError("the items and labels do not fit the target at any scale")

    # The grid proposal: rows centred, items bottom-aligned in a row, each label centred under its item.
    item_w = [sizes[i][0] * scale for i in range(n)]
    item_h = [sizes[i][1] * scale for i in range(n)]
    lab_h = [labels[i].height + gap_label if labels[i] else 0 for i in range(n)]
    used_h = sum(max(item_h[i] for i in row) + max(lab_h[i] for i in row) for row in rows) + gap_y * (len(rows) - 1)
    want: dict[str, tuple[float, float, float, float]] = {}  # name -> (cx, cy, w, h), SVG coordinates
    y = top + (area_h - used_h) / 2
    for row in rows:
        cells = [max(item_w[i], labels[i].width if labels[i] else 0) for i in row]
        x = m + (area_w - sum(cells) - gap_x * (len(row) - 1)) / 2
        base = y + max(item_h[i] for i in row)
        for i, cell in zip(row, cells, strict=True):
            cx = x + cell / 2
            want[f"I{i}"] = (cx, base - item_h[i] / 2, item_w[i], item_h[i])
            if labels[i]:
                want[f"T{i}"] = (cx, base + gap_label + labels[i].height / 2, labels[i].width, labels[i].height)
            x += cell + gap_x
        y = base + max(lab_h[i] for i in row) + gap_y

    started = time.perf_counter()
    if engine == "penrose":
        shapes = _penrose(_program(want, rows, n, W, H, (m, top, W - m, bottom), gap_label, theme.seed))
        boxes = {s["name"].split("`")[1]: Box(s["x"], s["y"], s["w"], s["h"]) for s in shapes}
    else:
        boxes = {name: Box(cx - w / 2, cy - h / 2, w, h) for name, (cx, cy, w, h) in want.items()}
    items = tuple(PlacedItem(boxes[f"I{i}"], geos[i], _unit_scale(geos[i], boxes[f"I{i}"])) for i in range(n))
    for i in range(n):
        if labels[i]:
            texts.append(PlacedText(boxes[f"T{i}"], labels[i], "label"))
    solver_ms = (time.perf_counter() - started) * 1000
    return Layout(W, H, items, tuple(texts), len(rows), round(solver_ms))


def _unit_scale(geo: Geometry, box: Box) -> float:
    w, h = geo.size()
    return min(box.w / w, box.h / h)


def _program(want, rows, n, W, H, frame, gap_label, seed) -> dict:
    """The Penrose trio for the boxes in ``want``: SVG coordinates in, Penrose's (centred, y up) inside."""
    fx0, fy0, fx1, fy1 = frame
    px = lambda x: x - W / 2  # noqa: E731
    py = lambda y: H / 2 - y  # noqa: E731
    sub = [f"Box {name}" for name in want]
    sty = [f"canvas {{\n  width = {W}\n  height = {H}\n}}"]
    for name, (cx, cy, w, h) in want.items():
        sty.append(
            f"forall Box `{name}` {{\n  `{name}`.r = Rectangle {{\n    center: (?[{px(cx):.3f}], ?[{py(cy):.3f}])\n"
            f"    width: {w:.3f}\n"
            f"    height: {h:.3f}\n  }}\n"
            f"  ensure inRange(`{name}`.r.center[0], {px(fx0) + w / 2:.3f}, {px(fx1) - w / 2:.3f})\n"
            f"  ensure inRange(`{name}`.r.center[1], {py(fy1) + h / 2:.3f}, {py(fy0) - h / 2:.3f})\n"
            f"  encourage equal(`{name}`.r.center[0], {px(cx):.3f})\n"
            f"  encourage equal(`{name}`.r.center[1], {py(cy):.3f})\n}}"
        )
    rules = ["forall Box a; Box b {\n  ensure disjoint(a.r, b.r, 2)\n}"]
    for i in range(n):
        if f"T{i}" in want:
            ih, th = want[f"I{i}"][3], want[f"T{i}"][3]
            # the label hangs under its own item, centred on it
            rules.append(
                f"forall Box `I{i}`; Box `T{i}` {{\n"
                f"  ensure lessThan(`T{i}`.r.center[1], `I{i}`.r.center[1] - {ih / 2 + th / 2 + gap_label * 0.5:.3f})\n"
                f"  ensure equal(`T{i}`.r.center[0], `I{i}`.r.center[0])\n}}"
            )
    for row in rows:
        for a, b in zip(row, row[1:]):
            wa, wb = want[f"I{a}"][2], want[f"I{b}"][2]
            rules.append(
                f"forall Box `I{a}`; Box `I{b}` {{\n"
                f"  ensure lessThan(`I{a}`.r.center[0], `I{b}`.r.center[0] - {(wa + wb) / 2:.3f})\n}}"
            )
    return {
        "domain": "type Box\n",
        "substance": "\n".join(sub) + "\n",
        "style": "\n".join(sty + rules) + "\n",
        "variation": str(seed),
    }
