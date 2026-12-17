"""Structure layout: boxes joined by arrows (a flowchart, a tree), laid out by ELK's layered algorithm.

Every node and edge label is measured first, at the target's real text size, so ELK lays out the true boxes. ELK runs
for the textbook's direction and the turned one, with narrow and wide text wrapping, and the variant that fits the
screen biggest wins (the textbook's direction on a tie). Text is never enlarged; if no variant fits at full size, the
whole graph shrinks, and the text-size check decides whether that is still readable.
"""

from __future__ import annotations

from itertools import pairwise, product

from visual_draw.draw.measure import TextBox, measure
from visual_draw.draw.node import call
from visual_draw.draw.scene import (
    Box,
    Frame,
    PlacedText,
    Prim,
    Scene,
    arrowhead,
    boxes_overlap,
    light,
    segment_hits_box,
    wrap,
)
from visual_draw.draw.spec import Structure
from visual_draw.theme import Target, Theme

DIRECTIONS = {"down": "DOWN", "right": "RIGHT"}


def _node_text(text: str, size: float, max_w: float) -> list[TextBox]:
    return wrap(text, size, max_w)


def _graph(fig: Structure, direction: str, wrap_w: float, target: Target, seed: int) -> tuple[dict, dict]:
    size, small, gap = target.text_px["label"], target.text_px["small"], target.text_px["small"]
    pad_x, pad_y = size * 0.6, size * 0.3
    lines: dict[str, list[TextBox]] = {}
    children = []
    for node in fig.nodes:
        ls = _node_text(node.text, size, wrap_w)
        lines[node.id] = ls
        w = max(line.width for line in ls) + 2 * pad_x
        h = sum(line.height for line in ls) + 2 * pad_y
        if node.shape == "circle":
            w = h = max(w, h)
        children.append({"id": node.id, "width": w, "height": h})
    # Edge labels are placed after layout, beside their arrow: given to ELK, each one becomes a layer of its own and
    # roughly doubles a flowchart's height. The gap between layers is made just tall enough for one.
    edges = [{"id": f"e{i}", "sources": [e.source], "targets": [e.target]} for i, e in enumerate(fig.edges)]
    label_h = max((measure(e.label, small).height for e in fig.edges if e.label), default=0)
    graph = {
        "id": "root",
        "layoutOptions": {
            "elk.algorithm": "layered",
            "elk.direction": DIRECTIONS[direction],
            "elk.randomSeed": str(seed),
            "elk.edgeRouting": "ORTHOGONAL",
            "elk.spacing.nodeNode": str(gap * 1.5),
            "elk.layered.spacing.nodeNodeBetweenLayers": str(max(label_h + gap * 0.4, gap * 1.2)),
            "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
            "elk.padding": "[top=0,left=0,bottom=0,right=0]",
        },
        "children": children,
        "edges": edges,
    }
    return graph, lines


def _label_spot(route, lb: TextBox, routes, scene: Scene, off: float) -> Box:
    """Beside one of the arrow's straight runs, longest first, at its middle, then a quarter and three quarters along:
    right then left of a vertical run, above then below a horizontal one. The spot that touches the fewest lines,
    boxes and texts wins, the earliest among equals (on a small screen every spot may touch something; the checks then
    report it)."""
    candidates = []
    for a, b in sorted(pairwise(route), key=lambda s: -(abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))):
        for t in (0.5, 0.25, 0.75):
            mx, my = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            if abs(b[0] - a[0]) < abs(b[1] - a[1]):
                candidates += [
                    Box(mx + off, my - lb.height / 2, lb.width, lb.height),
                    Box(mx - off - lb.width, my - lb.height / 2, lb.width, lb.height),
                ]
            else:
                candidates += [
                    Box(mx - lb.width / 2, my - lb.height - off * 0.3, lb.width, lb.height),
                    Box(mx - lb.width / 2, my + off * 0.3, lb.width, lb.height),
                ]
    taken = [t.box for t in scene.texts] + [b for _, b in scene.blocks]
    segments = [seg for r in routes for seg in pairwise(r)]

    def touches(box: Box) -> int:
        return sum(segment_hits_box(p, q, box) for p, q in segments) + sum(boxes_overlap(box, t) for t in taken)

    return min(candidates, key=touches)


def compile_structure(fig: Structure, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    area = fr.area
    flows = [fig.flow] + [d for d in DIRECTIONS if d != fig.flow]
    best = None
    for rank, (direction, share) in enumerate(product(flows, (0.3, 0.45, 0.75))):
        graph, lines = _graph(fig, direction, area.w * share, target, theme.seed)
        laid = call("elk", {"graph": graph})["graph"]
        scale = min(area.w / laid["width"], area.h / laid["height"], 1.0)
        key = (round(scale, 3), -rank)
        if best is None or key > best[0]:
            best = (key, laid, lines, direction)
    assert best is not None
    (scale, _), laid, lines, direction = best

    ox = area.x + (area.w - laid["width"] * scale) / 2
    oy = area.y + (area.h - laid["height"] * scale) / 2
    at = lambda x, y: (ox + x * scale, oy + y * scale)  # noqa: E731
    c = theme.colours
    outline, line_w = target.stroke_px["outline"] * scale, target.stroke_px["line"] * scale
    shapes = {n.id: n for n in fig.nodes}
    for child in laid["children"]:
        node = shapes[child["id"]]
        x, y = at(child["x"], child["y"])
        box = Box(x, y, child["width"] * scale, child["height"] * scale)
        if node.shape == "circle":
            scene.prims.append(Prim("circle", c[node.colour], light(c[node.colour]), outline, centre=box.centre, r=box.w / 2))
        else:
            scene.prims.append(Prim("rect", c[node.colour], light(c[node.colour]), outline, rect=box))
        scene.blocks.append((node.text, box))
        ls = [measure(line.text, line.size_px * scale) for line in lines[node.id]]
        ty = box.y + (box.h - sum(line.height for line in ls)) / 2
        for line in ls:
            scene.texts.append(PlacedText(Box(box.x + (box.w - line.width) / 2, ty, line.width, line.height), line, "node"))
            ty += line.height
    arrow = target.text_px["small"] * 0.55 * scale
    routes: list[tuple[tuple[float, float], ...]] = []
    for edge in laid.get("edges", []):
        for section in edge.get("sections", []):
            pts = [section["startPoint"], *section.get("bendPoints", []), section["endPoint"]]
            routes.append(tuple(at(p["x"], p["y"]) for p in pts))
            scene.prims.append(Prim("path", c["c"], None, line_w, routes[-1]))
            scene.prims.append(arrowhead(routes[-1][-2], routes[-1][-1], arrow, c["c"]))
    for route, spec_edge in zip(routes, fig.edges, strict=True):
        if spec_edge.label:
            lb = measure(spec_edge.label, target.text_px["small"] * scale)
            box = _label_spot(route, lb, routes, scene, target.text_px["small"] * 0.3 * scale)
            scene.texts.append(PlacedText(box, lb, "label"))
    scene.engine, scene.rows = f"elk ({direction})", 0
