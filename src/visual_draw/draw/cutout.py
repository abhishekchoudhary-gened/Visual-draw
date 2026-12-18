"""Cutout: a textbook illustration cut out of its page, repainted in the theme's colours and traced into shapes, so it
is drawn like every other figure (crayon look, any screen, our own callout labels). Classic image processing only, no
model: a few milliseconds to a few hundred on one CPU core (OpenCV is held to one thread), and the same picture always gives the same shapes.

1. **Background**: the page's colour (the median of the picture's border) and every pixel near it that touches the
   border is background. What is left are the objects.
2. **Colours**: the objects' pixels are smoothed (so texture does not break areas into specks) and grouped into a few
   colours (k-means). Each group takes the nearest theme colour's hue, and its lightness moves ``flatten`` of the way
   to that colour's own (0 keeps the picture's shading, 1 paints it in the theme's flat colours).
3. **Shapes**: each colour's area is traced into polygons, drawn biggest first so smaller parts sit on top.
4. **Thin strokes**: a long line too thin to survive step 1's clean-up (a kite's string) is kept. When the textbook
   labels the picture (``drop_arrows``: the cutout has callouts), a straight line or bar standing on the page is its
   own label arrow, which our callouts replace, and is dropped. Without labels nothing is dropped: a pen held up is a
   straight grey bar too.
5. **Obstacles**: one convex outline per object, for placing callout labels around them (few and cheap for Penrose).
6. **Silhouettes**: each object's own outline (not its convex hull), which the layout inks over the fills so the
   cutout reads as drawn, like every other figure.

``feasible`` says, before any of this, whether a picture is a cutout at all: a flat illustration on a plain page is;
a photo or a full scene, with no plain page around it, is not (it stays a textbook crop).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

MAX_SIDE_PX = 900
"""Pictures are traced at most this big: enough detail for the web picture, and it bounds the work."""
PAGE_TOLERANCE = 28
"""How far (RGB distance) from the page's colour a pixel may be and still be background."""
MIN_PART_SHARE = 0.00025
WATERMARK_L = 205
"""Lab lightness (0–255) above which a nearly colourless pixel is the page or its watermark."""
WATERMARK_CHROMA = 10
"""A traced part smaller than this share of the picture is dropped (specks, stray strokes)."""
MAX_OBJECTS = 12
RECTANGLE_FILL = 0.85
"""An object filling this share of its bounding box is a framed picture (a photo, a full scene)."""
FRAMED_LIMIT = 0.4
"""A picture that is this much framed pictures stays a textbook crop."""
SEED = 7
NEUTRAL_ROLES = frozenset({"ink", "dim", "paper"})
"""Theme roles that are not colours: a repaint is never flattened toward them."""
THIN_MIN_LENGTH = 0.08
"""A thin stroke shorter than this share of the picture's longer side is a speck or a printed letter: dropped."""
STRAIGHT = 0.02
"""A stroke straying from its best straight line by at most this share of its length (or 1.5 px) is straight."""
ARROW_RATIO = 10
"""A grey or black part this many times longer than it is thick, standing on the page, is a printed arrow."""
BAR_FILL = 0.6
"""A straight bar fills most of its tightest enclosing rectangle; a curved stroke does not."""
LEVEL_DEGREES = 5
"""How far from level or upright a printed arrow with a head may lie."""
ON_PAGE = 0.6
"""The share of a part's surroundings that must be page for it to count as standing on the page."""

cv2.setNumThreads(1)
"""OpenCV would use every core for a few hundred milliseconds; one is enough, and leaves the rest to everything else."""


@dataclass(frozen=True)
class Feasibility:
    ok: bool
    background: float
    """The share of the picture that is plain page."""
    plain_border: float
    """The share of the border that is plain page: a photo or a full scene has almost none."""
    reason: str


@dataclass(frozen=True)
class Traced:
    width: float
    height: float
    parts: list[tuple[list[tuple[float, float]], str, str]]
    """(polygon, colour role, #hex in that role's hue at the area's own lightness), in pixels, biggest first."""
    objects: list[list[tuple[float, float]]]
    """One convex outline per object, biggest first."""
    silhouettes: list[list[tuple[float, float]]] = field(default_factory=list)
    """Each object's own outline, biggest first: what the layout inks."""
    shift: float = 0.0
    """How far the repaint moved the picture's colours: the area-weighted mean CIE76 distance (Lab, 0-100+) between each
    area's own colour and its repainted one. Under about 10 the cut-out looks much like the printed picture."""


def _load(png: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("not an image")
    scale = MAX_SIDE_PX / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def _background(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The background mask (page-coloured and touching the border), and the border's plain-page mask."""
    border = np.concatenate([image[0], image[-1], image[:, 0], image[:, -1]])
    page = np.median(border, axis=0)
    near = np.linalg.norm(image.astype(np.int16) - page, axis=2) < PAGE_TOLERANCE
    # A faint watermark (pale and nearly colourless, printed across the page) is page, not an object.
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.int16)
    near |= (lab[..., 0] >= WATERMARK_L) & (np.hypot(lab[..., 1] - 128, lab[..., 2] - 128) < WATERMARK_CHROMA)
    count, labels = cv2.connectedComponents(near.astype(np.uint8), connectivity=4)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    edge = edge[edge != 0] if near[0, 0] or count > 1 else edge
    background = np.isin(labels, edge) & near
    plain_border = np.linalg.norm(border.astype(np.int16) - page, axis=1) < PAGE_TOLERANCE
    return background, plain_border


def feasible(png: bytes) -> Feasibility:
    """Is this picture an illustration on a plain page, which can be cut out?"""
    image = _load(png)
    background, plain_border = _background(image)
    bg, border = float(background.mean()), float(plain_border.mean())
    if border < 0.8:
        return Feasibility(False, bg, border, f"only {border:.0%} of its border is plain page: a photo or a full scene")
    if bg < 0.2:
        return Feasibility(False, bg, border, f"only {bg:.0%} of it is plain page: the picture fills its frame")
    if bg > 0.97:
        return Feasibility(False, bg, border, "almost nothing on the page")
    framed = _framed_share(background)
    if framed >= FRAMED_LIMIT:
        return Feasibility(False, bg, border, f"{framed:.0%} of it is framed pictures (photos or full scenes)")
    return Feasibility(True, bg, border, f"{bg:.0%} plain page around the objects")


def _framed_share(background: np.ndarray) -> float:
    """How much of the drawing is framed pictures: objects that fill most of their own bounding box, as a photo or a
    full scene does. A cut-out-able illustration has an irregular outline."""
    fg = (~background).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    total = stats[1:, cv2.CC_STAT_AREA].sum() or 1
    framed = sum(
        stats[i, cv2.CC_STAT_AREA] for i in range(1, count)
        if stats[i, cv2.CC_STAT_AREA] / (stats[i, cv2.CC_STAT_WIDTH] * stats[i, cv2.CC_STAT_HEIGHT]) >= RECTANGLE_FILL
    )
    return framed / total


def _repaint(centres_bgr: np.ndarray, palette: dict[str, str], flatten: float = 0.0) -> list[tuple[str, str]]:
    """Each colour group's nearest theme role by hue, and its colour: that role's a/b (hue) at the group's own L
    (lightness) moved ``flatten`` of the way to the role's own L, in Lab. Greys and near-blacks take
    ``ink``/``dim``/``paper`` by lightness alone."""
    roles = [r for r in palette if r != "paper"]
    rgb = np.array([[int(palette[r][i : i + 2], 16) for i in (1, 3, 5)] for r in roles], np.uint8)
    theme_lab = cv2.cvtColor(rgb[None, :, ::-1], cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    lab = cv2.cvtColor(centres_bgr.clip(0, 255).astype(np.uint8)[None], cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    out = []
    for c in lab:
        chroma = float(np.hypot(c[1] - 128, c[2] - 128))
        if chroma < 12:  # a grey: keep it grey, at its own lightness
            role = "ink" if c[0] < 70 else "dim" if c[0] < 200 else "paper"
            new = np.array([c[0], 128, 128], np.float32)
        else:  # a colour: the nearest theme hue (a/b), at its own lightness
            role = roles[int(np.argmin(np.linalg.norm(theme_lab[:, 1:] - c[1:], axis=1)))]
            hue = theme_lab[roles.index(role)]
            # flattened only toward a real colour: a dull area nearest ink or dim keeps its own lightness, so a grey
            # shirt does not turn near-black
            pull = 0.0 if role in NEUTRAL_ROLES else flatten
            new = np.array([c[0] + (hue[0] - c[0]) * pull, hue[1], hue[2]], np.float32)
        bgr = cv2.cvtColor(new.clip(0, 255).astype(np.uint8)[None, None], cv2.COLOR_LAB2BGR)[0, 0]
        out.append((role, f"#{bgr[2]:02X}{bgr[1]:02X}{bgr[0]:02X}"))
    return out


MAX_POINTS = 160
SAMPLE = 40_000
"""Colours are found on at most this many pixels; every pixel then takes the nearest one."""


def _simplify(contour: np.ndarray, side: int) -> np.ndarray:
    """The contour with as few points as keep its shape, at most ``MAX_POINTS`` (a looser fit only when needed)."""
    epsilon = 0.0018 * side
    poly = cv2.approxPolyDP(contour, epsilon, True)
    while len(poly) > MAX_POINTS:
        epsilon *= 1.5
        poly = cv2.approxPolyDP(contour, epsilon, True)
    return poly.reshape(-1, 2)


def _straight(points: np.ndarray, percentile: float = 100) -> bool:
    """Do the points (x, y) lie along one straight line? ``percentile`` below 100 lets a few points (an arrowhead)
    stray."""
    vx, vy, x0, y0 = cv2.fitLine(points.astype(np.float32), cv2.DIST_L2, 0, 0.01, 0.01).ravel()
    stray = float(np.percentile(np.abs((points[:, 0] - x0) * vy - (points[:, 1] - y0) * vx), percentile))
    length = float(np.ptp(points, axis=0).max())
    return stray <= max(1.5, STRAIGHT * length)


def _on_page(shape: np.ndarray, background: np.ndarray, kernel: np.ndarray) -> bool:
    """Is most of what surrounds this shape (a 0/1 mask) plain page?"""
    ring = cv2.dilate(shape, kernel, iterations=3).astype(bool) & ~shape.astype(bool)
    return bool(ring.any()) and float(background[ring].mean()) >= ON_PAGE


def _thin_strokes(
    raw: np.ndarray, fg: np.ndarray, kernel: np.ndarray, side: int, drop_arrows: bool
) -> tuple[np.ndarray, np.ndarray]:
    """The long thin strokes the clean-up removed: as found, and thickened so they still show once the picture is
    shrunk. Short ones (specks, printed letters) are left out, and so are straight ones when ``drop_arrows``."""
    thin = raw & (1 - fg)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(thin, kernel), connectivity=8)
    keep = np.zeros_like(thin)
    for i in range(1, count):
        if max(stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]) < THIN_MIN_LENGTH * side:
            continue
        stroke = (labels == i) & (thin > 0)
        if not (drop_arrows and _straight(np.column_stack(np.nonzero(stroke))[:, ::-1])):
            keep[stroke] = 1
    width = max(3, round(side / 250))
    return keep, cv2.dilate(keep, np.ones((width, width), np.uint8))


def _printed_arrow(contour: np.ndarray, colour_bgr: np.ndarray, background: np.ndarray, kernel: np.ndarray) -> bool:
    """The textbook's own label arrow: a long, thin, grey or black bar standing on the page, either solid (it fills its
    tightest rectangle) or, with an arrowhead that spoils the fill, lying level or upright and straight. A curved stroke
    (a string, an outline) is neither."""
    (_, _), (w, h), angle = cv2.minAreaRect(contour)
    thick, long = min(w, h), max(w, h)
    if thick <= 0 or long / thick < ARROW_RATIO:
        return False
    lab = cv2.cvtColor(colour_bgr.clip(0, 255).astype(np.uint8)[None, None], cv2.COLOR_BGR2LAB)[0, 0].astype(float)
    if np.hypot(lab[1] - 128, lab[2] - 128) >= WATERMARK_CHROMA * 2:
        return False
    solid = cv2.contourArea(contour) >= BAR_FILL * w * h
    level = min(angle % 90, 90 - angle % 90) <= LEVEL_DEGREES
    if not (solid or (level and _straight(contour.reshape(-1, 2), percentile=90))):
        return False
    shape = np.zeros(background.shape, np.uint8)
    cv2.drawContours(shape, [contour], -1, 1, cv2.FILLED)
    return _on_page(shape, background, kernel)


def trace(
    png: bytes, palette: dict[str, str], colours: int = 10, drop_arrows: bool = False, flatten: float = 0.0
) -> Traced:
    """Cut the objects out, repaint them in ``palette`` (role -> #hex, ``paper`` included), and trace them.
    ``drop_arrows``: the textbook labels this picture, so its own straight label arrows are dropped. ``flatten``: how far
    each colour's lightness moves to its theme colour's (step 2)."""
    image = _load(png)
    height, width = image.shape[:2]
    background, _ = _background(image)
    kernel = np.ones((3, 3), np.uint8)
    raw = (~background).astype(np.uint8)
    bodies = cv2.morphologyEx(raw, cv2.MORPH_OPEN, kernel)
    strokes, thick_strokes = _thin_strokes(raw, bodies, kernel, max(width, height), drop_arrows)
    fg = bodies | thick_strokes
    min_area = MIN_PART_SHARE * width * height

    smooth = cv2.medianBlur(image, 5)
    if strokes.any():  # the blur would wash a thin line out to page colour: it keeps its own
        smooth[thick_strokes.astype(bool) & ~bodies.astype(bool)] = (
            image[strokes.astype(bool)].mean(axis=0)
        )
    mask = fg.astype(bool)
    pixels = smooth[mask].astype(np.float32)
    if len(pixels) < colours:
        return Traced(width, height, [], [])
    rng = np.random.default_rng(SEED)
    sample = pixels[rng.choice(len(pixels), min(SAMPLE, len(pixels)), replace=False)]
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    cv2.setRNGSeed(SEED)
    _, _, centres = cv2.kmeans(sample, colours, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    nearest = np.argmin(((pixels[:, None, :] - centres[None]) ** 2).sum(axis=2), axis=1)
    label_image = np.full((height, width), -1, np.int32)
    label_image[mask] = nearest

    # Each traced area is repainted from its own average colour, not its group's: a small area that k-means merged
    # with a bigger one of a similar colour (a yellow sun in a yellow-green field) keeps its own hue.
    found: list[tuple[float, np.ndarray, np.ndarray]] = []
    for k in range(len(centres)):
        group = cv2.morphologyEx((label_image == k).astype(np.uint8), cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(group, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            if area < min_area:
                continue
            poly = _simplify(c, max(width, height))
            if len(poly) < 3:
                continue
            own = np.zeros((height, width), np.uint8)
            cv2.drawContours(own, [c], -1, 1, cv2.FILLED)
            own &= group
            colour = np.array(cv2.mean(smooth, mask=own)[:3], np.float32)
            if drop_arrows and _printed_arrow(c, colour, background, kernel):
                continue
            found.append((area, poly, colour))
    paint = _repaint(np.array([f[2] for f in found], np.float32), palette, flatten) if found else []
    parts = sorted(
        ((area, [(float(x), float(y)) for x, y in poly], role, hex_colour)
         for (area, poly, _), (role, hex_colour) in zip(found, paint, strict=True)),
        key=lambda p: -p[0],
    )

    # Obstacles are the bodies of what is drawn: not the printed arrows dropped above, and not a thin string, which
    # would join two objects into one outline covering both.
    drawn = np.zeros((height, width), np.uint8)
    for _, poly, _ in found:
        cv2.fillPoly(drawn, [poly.astype(np.int32)], 1)
    drawn = cv2.morphologyEx(drawn & bodies, cv2.MORPH_OPEN, kernel)
    count, comp, stats, _ = cv2.connectedComponentsWithStats(drawn, connectivity=8)
    big = sorted((i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= min_area * 4),
                 key=lambda i: -stats[i, cv2.CC_STAT_AREA])[:MAX_OBJECTS]
    objects, silhouettes = [], []
    for i in big:
        own = (comp == i).astype(np.uint8)
        hull = cv2.convexHull(cv2.findNonZero(own)).reshape(-1, 2)
        objects.append([(float(x), float(y)) for x, y in hull])
        contours, _ = cv2.findContours(own, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        edge = _simplify(max(contours, key=cv2.contourArea), max(width, height))
        if len(edge) >= 3:
            silhouettes.append([(float(x), float(y)) for x, y in edge])
    shift = _shift([f[0] for f in found], [f[2] for f in found], [h for _, h in paint]) if found else 0.0
    return Traced(width, height, [(p, r, h) for _, p, r, h in parts], objects, silhouettes, shift)


def _lab(bgr: np.ndarray) -> np.ndarray:
    """8-bit BGR colours as CIE Lab (L 0-100, a and b about -128..127)."""
    lab = cv2.cvtColor(bgr.clip(0, 255).astype(np.uint8)[None], cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    return np.column_stack([lab[:, 0] * 100 / 255, lab[:, 1] - 128, lab[:, 2] - 128])


def _shift(areas: list[float], own_bgr: list[np.ndarray], repainted: list[str]) -> float:
    new = np.array([[int(h[i : i + 2], 16) for i in (5, 3, 1)] for h in repainted], np.float32)
    distance = np.linalg.norm(_lab(np.array(own_bgr, np.float32)) - _lab(new), axis=1)
    return round(float(np.average(distance, weights=np.array(areas, np.float64))), 1)
