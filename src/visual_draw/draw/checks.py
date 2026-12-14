"""The checks a drawn picture must pass on its target, named like production's render checks so results compare.

- ``text-bounds``: text outside the frame or into the margin.
- ``text-overlap``: a text box overlapping another text box or a shape's box.
- ``shape-overlap``: two shapes' boxes overlapping.
- ``text-size``: the smallest text shorter than the target's readable minimum (production's ``text_too_small``).
``repeatable`` (the same spec gives the same bytes) is checked by the pipeline, which draws twice.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from visual_draw.draw.layout import Box, Layout
from visual_draw.theme import Target

TOLERANCE_PX = 0.5


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str

    def as_dict(self) -> dict:
        return asdict(self)


def _overlap(a: Box, b: Box) -> bool:
    return min(a.right, b.right) - max(a.x, b.x) > TOLERANCE_PX and min(a.bottom, b.bottom) - max(a.y, b.y) > TOLERANCE_PX


def check(lay: Layout, target: Target) -> list[Check]:
    m = target.margin - TOLERANCE_PX
    out_of_frame = [
        t.text.text for t in lay.texts
        if t.box.x < m or t.box.y < m or t.box.right > lay.width - m or t.box.bottom > lay.height - m
    ]
    texts = [(t.text.text, t.box) for t in lay.texts]
    shapes = [(f"shape {i + 1}", it.box) for i, it in enumerate(lay.items)]
    text_hits = [
        f"{a} / {b}" for i, (a, ba) in enumerate(texts) for b, bb in texts[i + 1:] + shapes if _overlap(ba, bb)
    ]
    shape_hits = [f"{a} / {b}" for i, (a, ba) in enumerate(shapes) for b, bb in shapes[i + 1:] if _overlap(ba, bb)]
    smallest = min(lay.texts, key=lambda t: t.box.h)
    return [
        Check("text-bounds", not out_of_frame, ", ".join(out_of_frame) or "all text inside the frame"),
        Check("text-overlap", not text_hits, "; ".join(text_hits) or "no overlapping text"),
        Check("shape-overlap", not shape_hits, "; ".join(shape_hits) or "no overlapping shapes"),
        Check(
            "text-size",
            smallest.box.h >= target.min_text_px,
            f"smallest text {smallest.box.h:.1f} px tall ({smallest.text.size_px:g} px font, "
            f"'{smallest.text.text}'), minimum {target.min_text_px:g} px",
        ),
    ]
