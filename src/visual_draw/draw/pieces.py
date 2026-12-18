"""Shared by the kinds that mix words and pictures (``words.py``, ``mindmap.py``, ``cards.py``): cutting a part out of
the figure's picture, placing it in a box (cut out and inked when it can be, else the picture as printed), fitting
words to a box at the largest size a screen allows, and where a line leaves a box.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image

from visual_draw.draw.crop import compile_crop
from visual_draw.draw.cutout import feasible
from visual_draw.draw.cutout_layout import compile_cutout
from visual_draw.draw.measure import TextBox
from visual_draw.draw.scene import Box, Frame, Point, Scene, wrap
from visual_draw.draw.sequence import DoesNotFit
from visual_draw.draw.spec import Crop, Cutout, Region
from visual_draw.theme import Target, Theme

SIZE_STEP = 0.92
"""Each smaller font tried is this much of the one before, down to the target's minimum."""


def sizes(target: Target, start: float) -> list[float]:
    """Font sizes to try, largest first: ``start`` down to the target's minimum font size."""
    out, size = [], start
    while size >= target.min_font_px:
        out.append(size)
        size *= SIZE_STEP
    return out or [target.min_font_px]


def cut_region(image: str, region: Region) -> str:
    """The part of the figure's picture at ``region`` (fractions), saved beside it once, named by its content."""
    with Image.open(image) as im:
        w, h = im.size
        left, top, right, bottom = region
        box = (int(left * w), int(top * h), max(int(right * w), int(left * w) + 1), max(int(bottom * h), int(top * h) + 1))
        part = im.convert("RGB").crop(box)
    digest = hashlib.sha256(part.tobytes() + repr(part.size).encode()).hexdigest()[:16]
    path = Path(image).parent / f"part-{digest}.png"
    if not path.exists():
        part.save(path, "PNG", compress_level=1)
    return str(path)


def aspect(path: str) -> float:
    with Image.open(path) as im:
        return im.width / max(im.height, 1)


def place_picture(path: str, box: Box, target: Target, theme: Theme, scene: Scene, gap: float) -> str:
    """Draw the picture at ``path`` inside ``box``: cut out and inked like any cutout when it can be, else as printed.
    Returns how (``cutout`` or ``crop``). The scene's own engine, look and callout record are left as they were."""
    kept = scene.engine, scene.look, scene.callout_misses, scene.picture_text_px
    blocks = len(scene.blocks)  # the picture lies inside the caller's own block (a card, a centre): not another one
    how = "crop"
    with open(path, "rb") as fh:
        if feasible(fh.read()).ok:
            try:
                compile_cutout(Cutout(image=path), Frame(box, [], gap), target, theme, scene)
                how = "cutout"
            except ValueError:  # nothing to cut out after all
                pass
    if how == "crop":
        compile_crop(Crop(image=path), Frame(box, [], gap), target, theme, scene)
    scene.engine, scene.look, scene.callout_misses, scene.picture_text_px = kept
    del scene.blocks[blocks:]
    return how


def fit_words(
    paragraphs: list[str], max_w: float, max_h: float, target: Target, start: float, heading: str | None = None,
) -> list[list[TextBox]] | None:
    """The paragraphs (and a bold heading first) wrapped to ``max_w`` at the largest size whose lines fit in ``max_h``,
    one list of lines per paragraph; None when not even the minimum size fits."""
    for size in sizes(target, start):
        blocks = ([wrap(heading, size, max_w, "bold")] if heading else []) + [wrap(p, size, max_w) for p in paragraphs]
        if any(line.width > max_w for lines in blocks for line in lines):
            continue  # one word wider than the box: smaller
        if words_height(blocks) <= max_h:
            return blocks
    return None


def words_height(blocks: list[list[TextBox]]) -> float:
    """Lines stacked, with half a line between paragraphs."""
    lines = [line for lines in blocks for line in lines]
    return sum(line.height for line in lines) + sum(lines_[0].height * 0.4 for lines_ in blocks[1:] if lines_)


def must_fit(blocks: list[list[TextBox]] | None, what: str) -> list[list[TextBox]]:
    if blocks is None:
        raise DoesNotFit(f"{what} cannot be set at a readable size on this screen")
    return blocks


def edge_point(box: Box, toward: Point) -> Point:
    """Where a line from the box's centre toward ``toward`` leaves the box."""
    cx, cy = box.centre
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    t = min(box.w / 2 / abs(dx) if dx else float("inf"), box.h / 2 / abs(dy) if dy else float("inf"))
    return cx + dx * t, cy + dy * t
