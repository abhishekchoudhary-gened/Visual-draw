"""Diagram layout: the parts are drawn as the spec gives them (scaled to fit), and Penrose places the callout labels.

Code proposes the labels first: a column beside the drawing on each side, each label at its point's height. When that
already keeps every rule, it is the layout, and no solver runs (most figures: a few milliseconds instead of Penrose's
10–30 s and several cores). Otherwise Penrose places them, starting from the proposal. Each label is a box Penrose
may move. The rules (``ensure``): stay inside the frame, never touch a part (polygons, lines and curves are exact
obstacles, not bounding boxes), never touch another label. The wish (``encourage nearPt``): sit as close as possible
to the point its arrow points at. A fixed seed makes it repeatable.
"""

from __future__ import annotations

import math
import time

from visual_draw.draw.measure import TextBox, measure
from visual_draw.draw.node import call
from visual_draw.draw.scene import Box, Frame, PlacedText, Point, Prim, Scene, arrowhead, boxes_overlap, segment_hits_box
from visual_draw.draw.spec import CirclePart, Diagram, PathPart, PolygonPart, RectPart
from visual_draw.theme import Target, Theme


PAD = 0.6
"""How far (a share of the frame's gap) a label keeps from a part, the title, the caption and every other label."""


def _catmull_rom(points: tuple[Point, ...], steps: int = 4) -> list[Point]:
    """Sample a smooth curve through the points (what the curve looks like, for obstacles)."""
    if len(points) < 3:
        return list(points)
    pts = [points[0], *points, points[-1]]
    out: list[Point] = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(  # type: ignore[arg-type]
                0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)
            ))
    out.append(points[-1])
    return out


def _bounds(fig: Diagram) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for part in fig.parts:
        match part.shape:
            case PolygonPart(points=pts) | PathPart(points=pts):
                xs += [p[0] for p in pts]
                ys += [p[1] for p in pts]
            case CirclePart(centre=(cx, cy), r=r):
                xs += [cx - r, cx + r]
                ys += [cy - r, cy + r]
            case RectPart(corner=(x, y), size=(w, h)):
                xs += [x, x + w]
                ys += [y, y + h]
    return min(xs), min(ys), max(xs), max(ys)


def _proposal(anchors: list[Point], labels: list[TextBox], left: bool, x: float, area: Box, gap: float) -> dict[int, Box]:
    """A column of labels beside the drawing, each at its point's height, kept the labels' clearance from the area's
    edges and from each other: pushed down where they crowd, then up where they run off the bottom."""
    clear = gap * PAD * 1.1
    idx = sorted(range(len(labels)), key=lambda i: anchors[i][1])
    ys: dict[int, float] = {}
    y_min = area.y + clear
    for i in idx:
        ys[i] = max(anchors[i][1] - labels[i].height / 2, y_min)
        y_min = ys[i] + labels[i].height + clear
    y_max = area.bottom - clear
    for i in reversed(idx):
        ys[i] = min(ys[i], y_max - labels[i].height)
        y_max = ys[i] - clear
    return {i: Box(x - labels[i].width if left else x, ys[i], labels[i].width, labels[i].height) for i in idx}


def _inside(p: Point, poly: list[Point]) -> bool:
    """Even-odd rule: is the point inside the polygon?"""
    x, y = p
    hit = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def _clear(boxes: dict[int, Box], obstacles: list[tuple[str, list[Point]]], area: Box, pad: float) -> bool:
    """Do the labels already keep every rule Penrose would hold them to: inside the area, and ``pad`` clear of every
    obstacle and of each other?"""
    grown = {i: Box(b.x - pad, b.y - pad, b.w + 2 * pad, b.h + 2 * pad) for i, b in boxes.items()}
    if any(b.x < area.x or b.y < area.y or b.right > area.right or b.bottom > area.bottom for b in boxes.values()):
        return False
    ids = list(boxes)
    if any(boxes_overlap(grown[a], boxes[b], 0) for k, a in enumerate(ids) for b in ids[k + 1 :]):
        return False
    for kind, pts in obstacles:
        for g in grown.values():
            if kind == "Circle":
                (cx, cy), (r, _) = pts
                if math.hypot(cx - min(max(cx, g.x), g.right), cy - min(max(cy, g.y), g.bottom)) < r:
                    return False
                continue
            edges = zip(pts, pts[1:] + (pts[:1] if kind == "Polygon" else []), strict=False)
            if any(segment_hits_box(p, q, g) for p, q in edges) or (kind == "Polygon" and _inside(g.centre, pts)):
                return False
    return True


def compile_diagram(
    fig: Diagram, fr: Frame, target: Target, theme: Theme, scene: Scene, outlines: list[list[Point]] | None = None
) -> None:
    """``outlines`` (in the diagram's units) replace the parts as the labels' obstacles: a traced cutout has hundreds of
    small parts, and a few object outlines keep Penrose fast."""
    area, gap = fr.area, fr.gap
    c = theme.colours
    ux0, uy0, ux1, uy1 = _bounds(fig)
    # every callout's point lies inside the drawing's bounds, so no arrow points outside the picture's area
    for co in fig.callouts:
        ux0, uy0, ux1, uy1 = min(ux0, co.at[0]), min(uy0, co.at[1]), max(ux1, co.at[0]), max(uy1, co.at[1])
    ucx = (ux0 + ux1) / 2
    labels = [measure(co.text, target.text_px["label"]) for co in fig.callouts]
    on_left = [co.at[0] < ucx for co in fig.callouts]
    lead = gap * 2.5
    col_l = max((lb.width for lb, lft in zip(labels, on_left, strict=True) if lft), default=0)
    col_r = max((lb.width for lb, lft in zip(labels, on_left, strict=True) if not lft), default=0)
    body_w = area.w - (col_l + lead if col_l else 0) - (col_r + lead if col_r else 0)
    scale = min(body_w / (ux1 - ux0), area.h / (uy1 - uy0))
    bx = area.x + (col_l + lead if col_l else 0) + (body_w - (ux1 - ux0) * scale) / 2
    by = area.y + (area.h - (uy1 - uy0) * scale) / 2
    px = lambda p: (bx + (p[0] - ux0) * scale, by + (p[1] - uy0) * scale)  # noqa: E731

    line_w = target.stroke_px["line"]
    obstacles: list[tuple[str, list[Point]]] = []  # (penrose kind, points in px)
    for part in fig.parts:
        stroke, fill = c[part.stroke] if part.stroke else None, c[part.fill] if part.fill else None
        width = line_w * (0.6 if part.weight == "thin" else 1)
        match part.shape:
            case PolygonPart(points=pts):
                pp = tuple(px(p) for p in pts)
                scene.prims.append(Prim("polygon", stroke, fill, width, pp))
                obstacles.append(("Polygon", list(pp)))
            case PathPart(points=pts, smooth=smooth):
                pp = tuple(px(p) for p in pts)
                scene.prims.append(Prim("curve" if smooth else "path", stroke, None, width, pp))
                obstacles.append(("Polyline", [px(p) for p in _catmull_rom(pts)] if smooth else list(pp)))
            case CirclePart(centre=centre, r=r):
                scene.prims.append(Prim("circle", stroke, fill, width, centre=px(centre), r=r * scale))
                cx, cy = px(centre)
                obstacles.append(("Circle", [(cx, cy), (r * scale, 0)]))
            case RectPart(corner=corner, size=(w, h)):
                x, y = px(corner)
                scene.prims.append(Prim("rect", stroke, fill, width, rect=Box(x, y, w * scale, h * scale)))
                obstacles.append(("Polygon", [(x, y), (x + w * scale, y), (x + w * scale, y + h * scale), (x, y + h * scale)]))

    if outlines is not None:
        obstacles = [("Polygon", [px(p) for p in hull]) for hull in outlines if len(hull) >= 3]
    # The title and caption are obstacles too: a label must not sit on them, nor its arrow run through them.
    for t in fr.texts:
        b = t.box
        obstacles.append(("Polygon", [(b.x, b.y), (b.right, b.y), (b.right, b.bottom), (b.x, b.bottom)]))
    anchors = [px(co.at) for co in fig.callouts]
    body_left, body_right = bx, bx + (ux1 - ux0) * scale
    start: dict[int, Box] = {}
    for side in (True, False):
        ids = [i for i in range(len(labels)) if on_left[i] == side]
        col = _proposal([anchors[i] for i in ids], [labels[i] for i in ids], side,
                        body_left - lead if side else body_right + lead, area, gap)
        start |= {ids[k]: box for k, box in col.items()}

    started = time.perf_counter()
    solved = bool(labels) and not _clear(start, obstacles, area, gap * PAD)
    placed = _penrose(start, anchors, obstacles, area, target, gap, theme.seed) if solved else start
    scene.solver_ms = round((time.perf_counter() - started) * 1000) if solved else 0
    head = target.text_px["small"] * 0.5
    for i, (co, lb) in enumerate(zip(fig.callouts, labels, strict=True)):
        box = placed[i]
        scene.texts.append(PlacedText(box, lb, "label"))
        ax, ay = anchors[i]
        # the arrow leaves the label from the side facing its point: above or below when the point is over or under
        # the label, else from its left or right edge at mid-height
        g = gap * 0.3
        if box.x <= ax <= box.right:
            sx, sy = ax, box.bottom + g if ay > box.bottom else box.y - g
        else:
            sx, sy = box.right + g if ax > box.right else box.x - g, box.centre[1]
        scene.prims.append(Prim("path", c["ink"], None, line_w * 0.7, ((sx, sy), (ax, ay))))
        scene.prims.append(arrowhead((sx, sy), (ax, ay), head, c["ink"]))
        scene.leaders.append((len(scene.texts) - 1, (sx, sy), (ax, ay)))
    scene.engine = "penrose (labels)" if solved else "labels beside"


def _penrose(start: dict[int, Box], anchors: list[Point], obstacles, area: Box, target: Target, gap: float, seed: int):
    W, H = target.width, target.height
    pxc = lambda x: x - W / 2  # noqa: E731
    pyc = lambda y: H / 2 - y  # noqa: E731
    pt = lambda p: f"({pxc(p[0]):.3f}, {pyc(p[1]):.3f})"  # noqa: E731
    sub, sty = [], [f"canvas {{\n  width = {W}\n  height = {H}\n}}"]
    for k, (kind, pts) in enumerate(obstacles):
        sub.append(f"Ob O{k}")
        if kind == "Circle":
            body = f"    center: {pt(pts[0])}\n    r: {pts[1][0]:.3f}"
        else:
            body = f"    points: [{', '.join(pt(p) for p in pts)}]" + ("\n    strokeWidth: 2" if kind == "Polyline" else "")
        sty.append(f"forall Ob `O{k}` {{\n  `O{k}`.s = {kind} {{\n{body}\n  }}\n}}")
    for i, box in start.items():
        sub.append(f"Lab T{i}")
        cx, cy = box.centre
        ax, ay = anchors[i]
        sty.append(
            f"forall Lab `T{i}` {{\n  `T{i}`.r = Rectangle {{\n    center: (?[{pxc(cx):.3f}], ?[{pyc(cy):.3f}])\n"
            f"    width: {box.w:.3f}\n    height: {box.h:.3f}\n  }}\n"
            f"  ensure inRange(`T{i}`.r.center[0], {pxc(area.x) + box.w / 2:.3f}, {pxc(area.right) - box.w / 2:.3f})\n"
            f"  ensure inRange(`T{i}`.r.center[1], {pyc(area.bottom) + box.h / 2:.3f}, {pyc(area.y) - box.h / 2:.3f})\n"
            f"  encourage nearPt(`T{i}`.r, {pxc(ax):.3f}, {pyc(ay):.3f})\n}}"
        )
    pad = gap * PAD
    sty.append(f"forall Lab a; Ob o {{\n  ensure disjoint(a.r, o.s, {pad:.3f})\n}}")
    sty.append(f"forall Lab a; Lab b {{\n  ensure disjoint(a.r, b.r, {pad:.3f})\n}}")
    job = {"domain": "type Lab\ntype Ob\n", "substance": "\n".join(sub) + "\n", "style": "\n".join(sty) + "\n",
           "variation": str(seed)}
    shapes = call("penrose", job)["shapes"]
    return {int(s["name"].split("`")[1][1:]): Box(s["x"], s["y"], s["w"], s["h"]) for s in shapes if s["name"].startswith("`T")}
