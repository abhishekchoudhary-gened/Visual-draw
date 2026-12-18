"""The two crops of a textbook figure and how a point moves between them. Boxes are the page reader's
(ymin, xmin, ymax, xmax) on a 0–1000 page.

- **reference**: what a model is shown, production's own padding (``CHECK_BAND_PAD`` of the height above and below,
  ``REFERENCE_PAD_X`` of the width each side; the backend's ``figures._reference_box``).
- **tight**: what a learner is shown, ``TIGHT_PAD`` each side (``bridge/extract_figures.py``).
"""

from __future__ import annotations

Box = tuple[int, int, int, int]

CHECK_BAND_PAD = 0.25
REFERENCE_PAD_X = 0.15
TIGHT_PAD = 0.02


def reference_box(box: Box) -> Box:
    ymin, xmin, ymax, xmax = box
    dy, dx = round((ymax - ymin) * CHECK_BAND_PAD), round((xmax - xmin) * REFERENCE_PAD_X)
    return max(0, ymin - dy), max(0, xmin - dx), min(1000, ymax + dy), min(1000, xmax + dx)


def tight_box(box: Box) -> Box:
    ymin, xmin, ymax, xmax = box
    dy, dx = round((ymax - ymin) * TIGHT_PAD), round((xmax - xmin) * TIGHT_PAD)
    return max(0, ymin - dy), max(0, xmin - dx), min(1000, ymax + dy), min(1000, xmax + dx)


def move_point(at: tuple[float, float], source: Box, target: Box) -> tuple[float, float] | None:
    """A point given as fractions (x, y) of ``source`` as fractions of ``target``; None when it falls outside it."""
    sy0, sx0, sy1, sx1 = source
    ty0, tx0, ty1, tx1 = target
    px, py = sx0 + at[0] * (sx1 - sx0), sy0 + at[1] * (sy1 - sy0)
    x, y = (px - tx0) / ((tx1 - tx0) or 1), (py - ty0) / ((ty1 - ty0) or 1)
    return (x, y) if 0 <= x <= 1 and 0 <= y <= 1 else None


def move_region(region: tuple[float, float, float, float], source: Box, target: Box) -> tuple[float, float, float, float]:
    """A region (left, top, right, bottom as fractions of ``source``) as fractions of ``target``, clamped to it."""
    sy0, sx0, sy1, sx1 = source
    ty0, tx0, ty1, tx1 = target

    def x(f: float) -> float:
        return min(max((sx0 + f * (sx1 - sx0) - tx0) / ((tx1 - tx0) or 1), 0.0), 1.0)

    def y(f: float) -> float:
        return min(max((sy0 + f * (sy1 - sy0) - ty0) / ((ty1 - ty0) or 1), 0.0), 1.0)

    return x(region[0]), y(region[1]), x(region[2]), y(region[3])
