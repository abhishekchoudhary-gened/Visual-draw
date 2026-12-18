"""The colours of a cut-out: CIE Lab conversions, the nearest swatch of the palette, each swatch's theme role, and how
much the drawn cut-out looks like the picture."""

from __future__ import annotations

import cv2
import numpy as np

GREY_CHROMA = 8
"""A swatch with less chroma than this (Lab) is a grey."""
INK_L = 32
"""A swatch darker than this (Lab L, 0-100) is ink: the printed lines of an outline drawing."""


def lab_of(hexes: list[str]) -> np.ndarray:
    rgb = np.array([[int(h[i : i + 2], 16) for i in (1, 3, 5)] for h in hexes], np.uint8)
    return lab(rgb[:, ::-1].astype(np.float32))


def nearest_swatches(centres_lab: np.ndarray, swatches: list[str]) -> np.ndarray:
    """Each colour's nearest swatch (CIE76 in Lab): the index into ``swatches``."""
    lab = lab_of(swatches)
    return np.argmin(((centres_lab[:, None, :] - lab[None]) ** 2).sum(axis=2), axis=1)


def roles_of(swatches: list[str], palette: dict[str, str]) -> list[str]:
    """Each swatch's nearest theme role: greys and near-blacks by lightness, colours by hue."""
    roles = [r for r in palette if r != "paper"]
    theme = lab_of([palette[r] for r in roles])
    out = []
    for c in lab_of(swatches):
        if np.hypot(c[1], c[2]) < GREY_CHROMA:
            out.append("ink" if c[0] < INK_L else "dim" if c[0] < 80 else "paper")
        else:
            out.append(roles[int(np.argmin(np.linalg.norm(theme[:, 1:] - c[1:], axis=1)))])
    return out


def likeness(width: int, height: int, parts, image_lab: np.ndarray, fg: np.ndarray) -> tuple[float, float]:
    """How much the drawn cut-out looks like the picture: the overlap of what is drawn with the objects (intersection
    over union), and the mean colour difference over them (CIE76)."""
    canvas = np.full((height, width, 3), 255, np.uint8)
    drawn = np.zeros((height, width), np.uint8)
    for poly, _, hex_colour in parts:
        pts = [np.round(np.array(poly)).astype(np.int32)]
        bgr = tuple(int(hex_colour[i : i + 2], 16) for i in (5, 3, 1))
        cv2.fillPoly(canvas, pts, bgr)
        cv2.fillPoly(drawn, pts, 1)
    covered = drawn.astype(bool)
    union = int((covered | fg).sum())
    iou = int((covered & fg).sum()) / union if union else 0.0
    diff = np.linalg.norm(lab(canvas.astype(np.float32)) - image_lab, axis=2)
    return round(iou, 3), round(float(diff[fg].mean()), 1) if fg.any() else 0.0


def lab(bgr: np.ndarray) -> np.ndarray:
    """BGR (0-255, any shape ending in 3) as CIE Lab with L 0-100 and a/b around 0."""
    flat = (bgr.reshape(-1, 1, 3) / 255.0).astype(np.float32)
    return cv2.cvtColor(flat, cv2.COLOR_BGR2LAB).reshape(bgr.shape)
