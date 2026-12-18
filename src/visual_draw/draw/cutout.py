"""Cutout: a textbook illustration cut out of its page, repainted in a palette and traced into shapes, so it is drawn
like every other figure (any screen, our own callout labels). Classic image processing only, no model: about a second
on one CPU core (OpenCV is held to one thread), and the same picture always gives the same shapes.

1. **Size**: a small picture is enlarged (smoothly) before tracing, and the route traces a sharp copy rendered from the
   PDF when there is one (``visual_draw.sharp``): traced at a hundred pixels, every edge is a staircase.
2. **Background**: the page's colour (the median of the picture's border) and every pixel near it that touches the
   border is background. What is left are the objects, less the printed letters of their labels (small thin marks).
3. **Colours**: the objects' pixels are smoothed, grouped into colours (k-means in Lab), and each group takes its
   nearest swatch of the palette (``cutout_colours``): a larger palette than the theme's, so a pink shape stays pink.
   Each pixel then takes its neighbours' most common colour, except on a printed line (thin, darker than both its
   sides); specks and the soft rims between colours join their neighbours, so every pixel belongs to a drawn area.
4. **Shapes**: each area becomes an exact shape when it is one (a rectangle, a polygon, a circle, an ellipse:
   ``vectorise``), else its smoothed outline. Areas are drawn whole, the ones enclosing more first, so what an area
   encloses is drawn over it: the picture is rebuilt with no gaps and no holes to cut.
5. **Thin strokes**: a long line too thin to survive step 2's clean-up (a kite's string) is kept. When the textbook
   labels the picture (``drop_arrows``: the cutout has callouts), a straight line or bar standing on the page is its
   own label arrow, which our callouts replace, and is dropped. Without labels nothing is dropped: a pen held up is a
   straight grey bar too.
6. **Obstacles and silhouettes**: one convex outline per object, for placing callout labels around them, and each
   object's own outline (its exact shape when it is one), which the layout inks over the fills. An outline drawing
   keeps its own printed lines instead.
7. **Likeness**: the traced areas are drawn back over the picture and compared (``cutout_colours.likeness``); the
   layout's ``likeness`` check fails a cut-out that does not look enough like it, and the figure falls back to the crop.

``feasible`` says, before any of this, whether a picture is a cutout at all: a flat illustration on a plain page is;
a photo or a full scene, with no plain page around it, is not (it stays a textbook crop).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

from visual_draw.draw.cutout_colours import INK_L, lab, lab_of, likeness, nearest_swatches, roles_of
from visual_draw.draw.vectorise import shape_of

MAX_SIDE_PX = 1400
"""Pictures are traced at most this big: enough detail for the web picture, and it bounds the work."""
MIN_SIDE_PX = 1000
"""A smaller picture is enlarged (smoothly, at most ``MAX_UPSCALE`` times) before tracing: a textbook crop can be a
hundred pixels across, and traced at that size every edge is a staircase."""
MAX_UPSCALE = 4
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
MIN_COLOURS = 12
"""At least this many colour groups are found; groups that land on the same swatch then merge."""
MODE_SIZE = 5
"""The window (pixels) over which a pixel takes its neighbours' most common colour."""
LINE_L = 45
"""A colour darker than this (Lab L) may be a printed line, however thin: it is never taken for a soft rim."""
LINE_CONTRAST = 20
"""How much darker (Lab L) than its surroundings on both sides a printed line is."""
LINE_MAX_SCALE = 3
"""On a picture enlarged more than this for tracing, a printed line is a pixel or two of blur: it is smoothed like the
rest (an enlarged picture's dark shading would otherwise be kept as noise)."""
LINE_ART = 0.04
"""A picture whose ink is at least this share of its objects, in thin lines, is an outline drawing: its colours run on
under the lines, and the lines are drawn over them."""
LINE_HALF_WIDTH = 0.006
"""Ink whose typical half-width is at most this share of the picture's longer side is lines, not solid shapes."""
GROW = 1.0
"""Free colour areas are pushed out by this many pixels (of the picture as printed) so neighbours overlap and no page
shows between them. Ink is not: it would thicken every printed line."""
SLIVER_PX = 0.8
"""A colour area no wider than this anywhere (pixels of the picture as printed, half-width) is the soft rim between
two colours, not an area of its own."""
LETTER_SHARE = 0.05
"""A mark smaller than this share of the picture's longer side may be a printed letter."""
LETTER_STROKE = 0.16
"""A small mark whose strokes are at most this thick (half-width, as a share of its size) is a letter, not a dot."""
WHOLE = 0.9
"""An object one shape covers this much of is outlined by that shape."""
PAGE_L = 97
"""A swatch at least this light (Lab L) is page white."""
SOLID = 0.5
"""An object that fills less than this share of its own outline is a frame or a ring: it is not outlined."""
"""An object one shape covers this much of is outlined by that shape."""
THIN_MIN_LENGTH = 0.08
"""A thin stroke shorter than this share of the picture's longer side is a speck or a printed letter: dropped."""
STRAIGHT = 0.02
"""A stroke straying from its best straight line by at most this share of its length (or 1.5 px) is straight."""
ARROW_RATIO = 10
"""A grey or black part this many times longer than it is thick, standing on the page, is a printed arrow."""
ARROW_STRAIGHT = 80
"""The share (percentile) of a printed arrow's outline that must lie along its line: the rest is its head."""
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
    area's own colour and its swatch. Under about 10 the cut-out looks much like the printed picture."""
    likeness: tuple[float, float] = (1.0, 0.0)
    """How much the drawn cut-out looks like the picture: (overlap with its objects, 0-1; mean colour difference, CIE76)."""
    line_art: bool = False
    """An outline drawing: its own printed lines are drawn over the colours, so it needs no outline of ours."""
    kinds: dict[str, int] = field(default_factory=dict)
    """How many areas became each kind of shape: rectangle, polygon, circle, ellipse, free."""


def _load(png: bytes, upscale: bool = False) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("not an image")
    side = max(image.shape[:2])
    if side > MAX_SIDE_PX:
        image = cv2.resize(image, None, fx=MAX_SIDE_PX / side, fy=MAX_SIDE_PX / side, interpolation=cv2.INTER_AREA)
    elif upscale and side < MIN_SIDE_PX:
        scale = min(MAX_UPSCALE, MIN_SIDE_PX / side)
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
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


SAMPLE = 40_000
"""Colours are found on at most this many pixels; every pixel then takes the nearest one."""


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
    if not (solid or (level and _straight(contour.reshape(-1, 2), percentile=ARROW_STRAIGHT))):
        return False
    shape = np.zeros(background.shape, np.uint8)
    cv2.drawContours(shape, [contour], -1, 1, cv2.FILLED)
    return _on_page(shape, background, kernel)


def _mode(labels: np.ndarray, mask: np.ndarray, size: int) -> np.ndarray:
    """Each pixel of ``mask`` takes the label most common around it: the soft edge a printed colour has (a pixel or two
    halfway between its neighbours) joins one of them instead of becoming a sliver of its own."""
    present = np.unique(labels[mask])
    best = np.zeros(labels.shape, np.float32)
    out = labels.copy()
    for value in present:
        share = cv2.blur((labels == value).astype(np.float32), (size, size))
        better = share > best
        out[better & mask] = value
        best = np.maximum(best, share)
    return out


def _fill_from_nearest(labels: np.ndarray, unknown: np.ndarray) -> np.ndarray:
    """``unknown`` pixels take the label of the nearest pixel that has one (never -1, the page around the objects)."""
    source = ~unknown & (labels >= 0)
    if not unknown.any() or not source.any():
        return labels
    _, nearest = cv2.distanceTransformWithLabels(
        (~source).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
    )
    lut = np.full(int(nearest.max()) + 1, -1, labels.dtype)
    lut[nearest[source]] = labels[source]
    out = labels.copy()
    out[unknown] = lut[nearest[unknown]]
    return out


def _absorb_specks(labels: np.ndarray, mask: np.ndarray, min_area: float, sliver: float, keep: set[int]) -> np.ndarray:
    """Areas smaller than ``min_area`` (texture, specks), and slivers no wider than ``sliver`` pixels anywhere (the
    soft rim between a colour and the page, or between two colours), take their neighbours' colour, so every pixel of
    the objects belongs to an area that is drawn: no holes, nothing lost. Labels in ``keep`` (ink) keep their slivers:
    a printed line is thin and is meant."""
    unknown = np.zeros(labels.shape, bool)
    for value in np.unique(labels[mask]):
        own = (labels == value).astype(np.uint8)
        count, comp, stats, _ = cv2.connectedComponentsWithStats(own, connectivity=8)
        small = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] < min_area]
        if int(value) not in keep:
            width = cv2.distanceTransform(own, cv2.DIST_L2, 3)
            for i in range(1, count):
                x, y, w, h, _ = stats[i]
                if w * h and float(width[y : y + h, x : x + w][comp[y : y + h, x : x + w] == i].max()) <= sliver:
                    small.append(i)
        if small:
            unknown |= np.isin(comp, small)
    unknown &= mask
    if unknown.all() or not unknown.any():
        return labels
    return _fill_from_nearest(labels, unknown)


def _areas(labels: np.ndarray, values, min_area: float):
    """Every connected area of each label in ``values``: (the area inside its outline, label, its mask cut to its box,
    x, y). The area inside its outline counts what it encloses: a ring of ink around a face encloses the face."""
    for value in values:
        count, comp, stats, _ = cv2.connectedComponentsWithStats((labels == value).astype(np.uint8), connectivity=8)
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if area < min_area:
                continue
            local = comp[y : y + h, x : x + w] == i
            contours, _ = cv2.findContours(local.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            filled = max(cv2.contourArea(c) for c in contours) if contours else 0.0
            yield max(float(area), filled), int(value), local, int(x), int(y)


def trace(
    png: bytes, palette: dict[str, str], colours: int = 10, drop_arrows: bool = False, swatches: list[str] | None = None
) -> Traced:
    """Cut the objects out, repaint them in ``swatches`` (#hex; the theme's own colours when none), and trace them into
    shapes. ``palette`` is the theme's (role -> #hex): each area records its nearest role. ``drop_arrows``: the
    textbook labels this picture, so its own straight label arrows are dropped."""
    swatches = list(swatches or palette.values())
    image = _load(png, upscale=True)
    scale = image.shape[1] / _load(png).shape[1]  # how much a small picture was enlarged for tracing
    height, width = image.shape[:2]
    side = max(width, height)
    background, _ = _background(image)
    kernel = np.ones((3, 3), np.uint8)
    raw = (~background).astype(np.uint8)
    bodies = cv2.morphologyEx(raw, cv2.MORPH_OPEN, kernel)
    strokes, thick_strokes = _thin_strokes(raw, bodies, kernel, side, drop_arrows)
    fg = (bodies | thick_strokes).astype(bool) & ~_letters(image, raw, side)
    min_area = MIN_PART_SHARE * width * height

    smooth = cv2.bilateralFilter(image, 9, 30, 5)
    if strokes.any():  # the filter would wash a thin line out to page colour: it keeps its own
        smooth[thick_strokes.astype(bool) & ~bodies.astype(bool)] = image[strokes.astype(bool)].mean(axis=0)
    image_lab = lab(smooth.astype(np.float32))
    pixels = image_lab[fg]
    if len(pixels) < colours:
        return Traced(width, height, [], [])
    rng = np.random.default_rng(SEED)
    sample = pixels[rng.choice(len(pixels), min(SAMPLE, len(pixels)), replace=False)].astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    cv2.setRNGSeed(SEED)
    k = min(max(colours, MIN_COLOURS), len(sample))
    _, _, centres = cv2.kmeans(sample, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    # Each pixel takes its group's swatch: groups that land on the same swatch become one colour, while a pink shape
    # stays pink.
    to_swatch = nearest_swatches(centres, swatches)
    group = np.argmin((centres**2).sum(axis=1)[None] - 2 * pixels @ centres.T, axis=1)  # nearest centre
    labels = np.full((height, width), -1, np.int32)
    labels[fg] = to_swatch[group]
    swatch_lab = lab_of(swatches)
    lines = {int(v) for v in np.unique(labels[fg]) if swatch_lab[v][0] < LINE_L}  # printed lines may be dark brown
    window = MODE_SIZE * round(scale) | 1
    # a printed line: a dark colour, darker than what lies on both sides of it (a black-hat of the lightness)
    lightness = image_lab[..., 0]
    hat = cv2.morphologyEx(lightness, cv2.MORPH_BLACKHAT, np.ones((window, window), np.uint8))
    printed = np.isin(labels, list(lines)) & (hat >= LINE_CONTRAST) & (scale <= LINE_MAX_SCALE)
    smoothed = _mode(labels, fg, window)
    labels = np.where(printed, labels, smoothed)  # a thin printed line is kept, not voted away by its neighbours
    labels[~fg] = -1
    dark = {int(v) for v in np.unique(labels[fg]) if swatch_lab[v][0] < INK_L}
    labels = _absorb_specks(labels, fg, min_area, SLIVER_PX * scale, lines)
    ink = np.isin(labels, list(dark)) if dark else np.zeros_like(fg)
    line_art = float(ink.sum()) >= LINE_ART * float(fg.sum()) and _thin(ink, side)
    roles = roles_of(swatches, palette)

    # Every area is drawn whole (no holes), the ones enclosing more first: what an area encloses is drawn after it,
    # over it. As every pixel of the objects belongs to some area, the picture is rebuilt with no gaps; a ring of
    # printed ink around a face is drawn, then the face inside it.
    found: list[tuple[float, np.ndarray, int, str]] = []  # (area enclosed, polygon, swatch, kind)
    shifts: list[tuple[float, float]] = []
    for area, value, local, x, y in _areas(labels, np.unique(labels[fg]), min_area):
        if drop_arrows:
            # every outline point, so the long straight shaft outweighs the head when judging straightness
            contours, _ = cv2.findContours(local.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            c = max(contours, key=cv2.contourArea) + np.array([x, y])
            own = image[y : y + local.shape[0], x : x + local.shape[1]][local].mean(axis=0)
            if _printed_arrow(c, own.astype(np.float32), background, kernel):
                continue
        shape = shape_of(local, x, y, side, 0.0 if value in dark else GROW * scale)
        if shape is None:
            continue
        found.append((area, shape[1], value, shape[0]))
        own_lab = image_lab[y : y + local.shape[0], x : x + local.shape[1]][local].mean(axis=0)
        shifts.append((float(local.sum()), float(np.linalg.norm(own_lab - swatch_lab[value]))))
    found.sort(key=lambda f: -f[0])
    parts = [([(float(px), float(py)) for px, py in poly], roles[v], swatches[v]) for _, poly, v, _ in found]

    # Obstacles and silhouettes are the bodies of what is drawn: not the printed arrows dropped above, and not a thin
    # string, which would join two objects into one outline covering both.
    # White areas are left out: the page enclosed by a matchstick triangle is drawn (white), but is not the object.
    drawn = np.zeros((height, width), np.uint8)
    for _, poly, v, _ in found:
        cv2.fillPoly(drawn, [np.round(poly).astype(np.int32)], 0 if swatch_lab[v][0] >= PAGE_L else 1)
    drawn = cv2.morphologyEx(drawn & bodies, cv2.MORPH_OPEN, kernel)
    count, comp, stats, _ = cv2.connectedComponentsWithStats(drawn, connectivity=8)
    big = sorted((i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= min_area * 4),
                 key=lambda i: -stats[i, cv2.CC_STAT_AREA])[:MAX_OBJECTS]
    objects, silhouettes = [], []
    for i in big:
        x, y, w, h, area = stats[i]
        own = comp[y : y + h, x : x + w] == i
        hull = cv2.convexHull(cv2.findNonZero(own.astype(np.uint8))).reshape(-1, 2) + np.array([x, y])
        objects.append([(float(px), float(py)) for px, py in hull])
        # an object that is one shape (a printed square) is outlined by that very shape, not a second trace of it
        if area < SOLID * _filled(own):
            continue  # a frame (a matchstick triangle): its outline would only run round the outside
        whole = next((parts[j][0] for j, f in enumerate(found) if f[0] >= WHOLE * area
                      and _inside(own, x, y, f[1])), None)
        if whole is None:
            traced_edge = shape_of(own, int(x), int(y), side)
            whole = [(float(px), float(py)) for px, py in traced_edge[1]] if traced_edge else None
        if whole:
            silhouettes.append(whole)
    total = sum(a for a, _ in shifts) or 1.0
    shift = round(sum(a * d for a, d in shifts) / total, 1)
    kinds = Counter(kind.split("-")[0] for *_, kind in found)
    alike = likeness(width, height, parts, image_lab, fg)
    # back to the picture's own pixels, as it was given (it may have been enlarged to be traced)
    def back(poly):
        return [(px / scale, py / scale) for px, py in poly]

    shrunk = {id(p): back(p) for p, _, _ in parts}
    return Traced(
        width / scale, height / scale, [(shrunk[id(p)], r, h) for p, r, h in parts], [back(o) for o in objects],
        [shrunk.get(id(e)) or back(e) for e in silhouettes], shift, alike, line_art, dict(kinds),
    )


def _filled(own: np.ndarray) -> float:
    contours, _ = cv2.findContours(own.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return max((cv2.contourArea(c) for c in contours), default=0.0)


def _letters(image: np.ndarray, raw: np.ndarray, side: int) -> np.ndarray:
    """The printed letters around a picture (its labels): small marks made of thin strokes, with what they enclose (the
    hole of an o). A dot is as wide as it is long, so it is kept; a letter's strokes are thin for its size."""
    border = np.concatenate([image[0], image[-1], image[:, 0], image[:, -1]])
    printed = (np.linalg.norm(image.astype(np.int16) - np.median(border, axis=0), axis=2) >= PAGE_TOLERANCE)
    count, comp, stats, _ = cv2.connectedComponentsWithStats(raw, connectivity=8)
    out = np.zeros(raw.shape, bool)
    for i in range(1, count):
        x, y, w, h, _ = stats[i]
        if max(w, h) >= LETTER_SHARE * side:
            continue
        own = comp[y : y + h, x : x + w] == i
        strokes = (own & printed[y : y + h, x : x + w]).astype(np.uint8)
        half = float(cv2.distanceTransform(cv2.copyMakeBorder(strokes, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0),
                                           cv2.DIST_L2, 3).max())
        if half <= LETTER_STROKE * max(w, h):
            out[y : y + h, x : x + w] |= own
    return out


def _inside(own: np.ndarray, x: int, y: int, poly: np.ndarray) -> bool:
    """Is the polygon's centre on this object (its mask, cut to its box at x, y)?"""
    cx, cy = (int(v) for v in np.round(poly.mean(axis=0) - (x, y)))
    return 0 <= cy < own.shape[0] and 0 <= cx < own.shape[1] and bool(own[cy, cx])


def _thin(mask: np.ndarray, side: int) -> bool:
    """Is this mostly thin lines (an outline drawing's ink), not solid blobs? Its typical half-width is small."""
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
    inner = dist[dist > 0]
    return bool(len(inner)) and float(np.percentile(inner, 90)) <= LINE_HALF_WIDTH * side
