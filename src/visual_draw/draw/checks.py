"""The checks a drawn picture must pass on its target, the same for every kind of figure. The first four are named
like production's render checks, so results compare.

- ``text-bounds``: text outside the frame or into the margin.
- ``text-overlap``: two text boxes overlapping.
- ``block-overlap``: two separate things (a sequence's items, a structure's boxes) overlapping.
- ``text-size``: the smallest font below the target's minimum font size, or the smallest line box below production's
  minimum (``text_too_small``). The font rule is the one that bites: production's line-box rule lets a 5.6 px font by.
- ``text-on-drawing``: drawn ink under a text box, measured in the picture rendered without its text. A node's pale
  fill is not ink; its outline and any line are.
- ``leader-crossing``: a callout's arrow running through another label.
- ``picture-text``: printed text inside a textbook crop shrunk below the minimum font size (an estimate).
- ``shape-size``: a shape drawn on its own scale too small to make out, or one unit of a growing sequence (a square, a
  dot spacing) too small to see.
- ``callout-target``: a cutout's callout pointing at no part of the drawing (the tracer lost the part it names).
- ``likeness``: a cutout that does not look enough like its picture (too little of it covered, or its colours too far off):
  the figure falls back to the textbook crop.
``repeatable`` (the same spec gives the same bytes) is checked by the pipeline, which draws twice.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from visual_draw.draw.scene import Box, Scene, boxes_overlap, segment_hits_box
from visual_draw.theme import Target

TOLERANCE_PX = 0.5
INK_LUMINANCE = 160
"""Darker than this is ink (lines, outlines, dots, strong fills); pale fills are lighter."""
INK_SHARE = 0.015
"""More than this share of a text box being ink fails it."""


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def _ink_share(page: Image.Image, box: Box) -> float:
    left, top = max(int(box.x) + 1, 0), max(int(box.y) + 1, 0)
    right, bottom = min(int(box.right) - 1, page.width), min(int(box.bottom) - 1, page.height)
    if right <= left or bottom <= top:
        return 0.0
    hist = page.crop((left, top, right, bottom)).histogram()
    return sum(hist[:INK_LUMINANCE]) / ((right - left) * (bottom - top))


def check(scene: Scene, target: Target, png_without_text: bytes) -> list[Check]:
    m = target.margin - TOLERANCE_PX
    out_of_frame = [
        t.text.text for t in scene.texts
        if t.box.x < m or t.box.y < m or t.box.right > scene.width - m or t.box.bottom > scene.height - m
    ]
    texts = [(t.text.text, t.box) for t in scene.texts]
    text_hits = [f"{a} / {b}" for i, (a, ba) in enumerate(texts) for b, bb in texts[i + 1:] if boxes_overlap(ba, bb, TOLERANCE_PX)]
    blocks = scene.blocks
    block_hits = [f"{a} / {b}" for i, (a, ba) in enumerate(blocks) for b, bb in blocks[i + 1:] if boxes_overlap(ba, bb, TOLERANCE_PX)]
    with Image.open(io.BytesIO(png_without_text)) as im:
        page = im.convert("L")
    inked = [f"{t.text.text} ({share:.0%})" for t in scene.texts if (share := _ink_share(page, t.box)) > INK_SHARE]
    crossings = [
        f"arrow of '{scene.texts[i].text.text}' through '{t.text.text}'"
        for i, p, q in scene.leaders for j, t in enumerate(scene.texts) if j != i and segment_hits_box(p, q, t.box)
    ]
    smallest = min(scene.texts, key=lambda t: t.box.h)
    tiniest = min(scene.texts, key=lambda t: t.text.size_px)
    size_ok = smallest.box.h >= target.min_text_px and tiniest.text.size_px >= target.min_font_px
    return [
        Check("text-bounds", not out_of_frame, ", ".join(out_of_frame) or "all text inside the frame"),
        Check("text-overlap", not text_hits, "; ".join(text_hits) or "no overlapping text"),
        Check("block-overlap", not block_hits, "; ".join(block_hits) or "no overlapping shapes or boxes"),
        Check(
            "text-size", size_ok,
            f"smallest font {tiniest.text.size_px:.3g} px ('{tiniest.text.text}'), minimum {target.min_font_px:g} px; "
            f"smallest line box {smallest.box.h:.1f} px, production's minimum {target.min_text_px:g} px",
        ),
        Check("text-on-drawing", not inked, "; ".join(inked) or "no text sits on the drawing"),
        Check("leader-crossing", not crossings, "; ".join(crossings) or "no arrow runs through another label"),
        _picture_text(scene, target),
        _shape_size(scene, target),
        _callout_target(scene),
        Check("likeness", *(scene.likeness or (True, "not a cut-out"))),
    ]


def _callout_target(scene: Scene) -> Check:
    misses = scene.callout_misses
    if misses is None:
        return Check("callout-target", True, "no callouts on a cut-out picture")
    return Check("callout-target", not misses,
                 f"pointing at nothing drawn: {', '.join(misses)}" if misses else "every callout points at the drawing")


def _shape_size(scene: Scene, target: Target) -> Check:
    problems, seen = [], []
    if scene.smallest_shape_px is not None:
        seen.append(f"smallest shape {scene.smallest_shape_px:.0f} px (minimum {target.min_shape_px:g})")
        if scene.smallest_shape_px < target.min_shape_px:
            problems.append(seen[-1])
    if scene.smallest_unit_px is not None:
        seen.append(f"smallest unit {scene.smallest_unit_px:.0f} px (minimum {target.min_unit_px:g})")
        if scene.smallest_unit_px < target.min_unit_px:
            problems.append(seen[-1])
    return Check("shape-size", not problems, "; ".join(problems or seen) or "no sequence items")


def _picture_text(scene: Scene, target: Target) -> Check:
    """A textbook crop's own printed text, once the crop is fitted to the screen (an estimate, see ``crop.py``)."""
    px = scene.picture_text_px
    if px is None:
        return Check("picture-text", True, "no printed text inside a picture")
    return Check(
        "picture-text", px >= target.picture_text_px,
        f"the picture's printed text is about {px:.1f} px once fitted, minimum {target.picture_text_px:g} px",
    )
