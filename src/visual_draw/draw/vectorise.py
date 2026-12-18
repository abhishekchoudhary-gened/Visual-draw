"""From a traced area's pixels to the shape that is drawn: an exact shape when the area is one (a rectangle, a
polygon with a few straight sides, a circle, an ellipse), else its outline smoothed, so a hand-drawn edge is a clean
curve and not a staircase of pixels. Classic geometry only (OpenCV), and the same mask always gives the same shape.

An exact shape is used only when it covers the area closely (``FIT``, the intersection over union of the two). The
simplest shape that fits within ``MARGIN`` of the best one wins: a rectangle, then a triangle or a quadrilateral, then
a circle or an ellipse, then a polygon with more sides, so a printed nonagon stays a nonagon and a printed dot stays
round.
"""

from __future__ import annotations

import cv2
import numpy as np

FIT = 0.93
"""How closely an exact shape must cover the area (intersection over union) to replace it."""
ROUND_FIT = 0.9
"""A circle or an ellipse may cover it a little less closely: a printed dot or a matchstick's head is round, if
irregular. A polygon that fits clearly better still wins (``MARGIN``)."""
MARGIN = 0.012
"""A simpler shape is taken over the best-fitting one when it fits within this much of it."""
MAX_SIDES = 12
"""A polygon with more sides than this is a curve, not a polygon."""
MIN_FIT_PX = 12
"""An area smaller than this across (in traced pixels) is too small to tell its shape: it is only smoothed."""
CIRCLE_POINTS = 48
SMOOTH = 0.0035
"""The outline of a free shape is smoothed over this share of the picture's longer side."""
DETAIL = 0.0012
"""A smoothed outline keeps every bend bigger than this share of the picture's longer side."""
MAX_POINTS = 240

def _iou(mask: np.ndarray, poly: np.ndarray) -> float:
    drawn = np.zeros_like(mask)
    cv2.fillPoly(drawn, [np.round(poly).astype(np.int32)], 1)
    union = int((drawn | mask).sum())
    return int((drawn & mask).sum()) / union if union else 0.0


def _circle(cx: float, cy: float, rx: float, ry: float, angle: float) -> np.ndarray:
    t = np.linspace(0, 2 * np.pi, CIRCLE_POINTS, endpoint=False)
    a = np.deg2rad(angle)
    x, y = rx * np.cos(t), ry * np.sin(t)
    return np.column_stack([cx + x * np.cos(a) - y * np.sin(a), cy + x * np.sin(a) + y * np.cos(a)])


def _candidates(contour: np.ndarray):
    """(kind, polygon, how closely it must fit), simplest first."""
    yield "rectangle", cv2.boxPoints(cv2.minAreaRect(contour)), FIT
    perimeter = cv2.arcLength(contour, True)
    hull = cv2.convexHull(contour)
    polys: dict[int, list[np.ndarray]] = {}
    # a convex shape's corners come cleanest from its hull; a concave one (an L, a star) needs its own outline
    for source in (hull, contour):
        for share in (0.045, 0.03, 0.02, 0.015, 0.01, 0.006):
            poly = cv2.approxPolyDP(source, share * perimeter, True).reshape(-1, 2).astype(np.float64)
            if 3 <= len(poly) <= MAX_SIDES:
                polys.setdefault(len(poly), []).append(poly)
    for n in sorted(k for k in polys if k <= 4):
        for poly in polys[n]:
            yield f"polygon-{n}", poly, FIT
    (cx, cy), r = cv2.minEnclosingCircle(contour)
    yield "circle", _circle(cx, cy, r, r, 0), ROUND_FIT
    if len(contour) >= 5:
        (ex, ey), (w, h), angle = cv2.fitEllipse(contour)
        yield "ellipse", _circle(ex, ey, w / 2, h / 2, angle), ROUND_FIT
    for n in sorted(k for k in polys if k > 4):
        for poly in polys[n]:
            yield f"polygon-{n}", poly, FIT


def smooth(contour: np.ndarray, side: int) -> np.ndarray:
    """A closed outline (N x 2) with the pixel staircase smoothed out, then simplified."""
    pts = contour.reshape(-1, 2).astype(np.float64)
    sigma = max(1.0, SMOOTH * side)
    if len(pts) > 6 * sigma:
        half = int(3 * sigma)
        k = np.exp(-0.5 * (np.arange(-half, half + 1) / sigma) ** 2)
        k /= k.sum()
        padded = np.concatenate([pts[-half:], pts, pts[:half]])
        pts = np.column_stack([np.convolve(padded[:, i], k, mode="valid") for i in (0, 1)])
    epsilon = DETAIL * side
    poly = cv2.approxPolyDP(pts.astype(np.float32).reshape(-1, 1, 2), epsilon, True)
    while len(poly) > MAX_POINTS:
        epsilon *= 1.5
        poly = cv2.approxPolyDP(pts.astype(np.float32).reshape(-1, 1, 2), epsilon, True)
    return poly.reshape(-1, 2).astype(np.float64)


def shape_of(local: np.ndarray, x0: int, y0: int, side: int, grow: float = 0.0) -> tuple[str, np.ndarray] | None:
    """The shape drawn for one connected area: ``local`` is its 0/1 mask cut to its bounding box, whose top-left corner
    is (x0, y0) in the picture. Returns (kind, polygon in the picture's pixels), or None when it has no outline.
    ``grow`` pushes a free outline out by about that many pixels, so neighbouring areas overlap and no page shows
    through the seam between them; an exact shape is not grown (it stands alone, or its neighbour covers it)."""
    pad = 3 + round(grow)
    local = cv2.copyMakeBorder(local.astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    offset = np.array([x0 - pad, y0 - pad], np.float64)
    contours, _ = cv2.findContours(local, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    if min(local.shape) - 2 * pad >= MIN_FIT_PX and len(contour) >= 8:
        scored = [(kind, poly, need, _iou(local, poly)) for kind, poly, need in _candidates(contour)]
        best = max((score for *_, score in scored), default=0.0)
        # the simplest shape that fits about as well as the best one: a nonagon is not taken for a circle, nor a
        # printed dot for a twelve-sided polygon
        for kind, poly, need, score in scored:
            if score >= max(need, best - MARGIN):
                return kind, poly + offset
    if grow:
        grown = cv2.dilate(local, np.ones((3, 3), np.uint8), iterations=max(1, round(grow)))
        contours, _ = cv2.findContours(grown, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        contour = max(contours, key=cv2.contourArea)
    poly = smooth(contour, side)
    return ("free", poly + offset) if len(poly) >= 3 else None
