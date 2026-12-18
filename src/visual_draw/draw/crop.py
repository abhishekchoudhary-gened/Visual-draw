"""Crop layout: the textbook's own picture, not redrawn. Its empty margin is trimmed, and it is scaled to fit the area
left by the title and caption, centred, never enlarged past ``MAX_UPSCALE``.

A crop with printed words in it (``has_text``) must keep them readable. The crop comes from a page rendered
``PAGE_WIDTH_PX`` wide, where a figure's printed text is about ``PRINTED_TEXT_PX`` tall; shrunk by the fit, it must
stay at or above the target's smallest font. That is an estimate, the same for every crop, and the run reports it.

When it would not (a full-width figure with words, on the 320 px screen), ``zoomed_pages`` shows the picture instead at
the scale that keeps its printed text at the minimum font, cut into up to ``MAX_PAGES`` overlapping pages in reading
order: the words stay readable and nothing is redrawn. A picture that would need more pages has no readable version on
that screen.
"""

from __future__ import annotations

import base64
import io
import math

from PIL import Image, ImageChops

from visual_draw.draw.scene import Box, Frame, Prim, Scene, frame
from visual_draw.draw.spec import Crop
from visual_draw.theme import Target, Theme

MAX_UPSCALE = 1.5
PAGE_WIDTH_PX = 1250
"""The width the backend renders a page at before cropping (``RAG_RENDER_WIDTH_PX``)."""
PRINTED_TEXT_PX = 19.0
"""About how tall a figure's printed text is on a page rendered ``PAGE_WIDTH_PX`` wide (9 pt type on A4)."""
MAX_PAGES = 4
"""The most pages a zoomed crop may take on one screen; more and the screen shows none."""
OVERLAP = 0.08
"""How much of a page the next one repeats, so a word cut at one page's edge is whole on the next."""
ZOOM_MARGIN = 1.02
"""A zoomed crop's printed text lands this much above the minimum font, so rounding cannot drop it below."""
TRIM_THRESHOLD = 24
"""How far from the corner pixel's colour a pixel must be to count as content, not margin."""


def trimmed(png: bytes) -> Image.Image:
    """The picture without its plain margin (the colour of its top-left pixel)."""
    with Image.open(io.BytesIO(png)) as im:
        page = im.convert("RGB")
    plain = Image.new("RGB", page.size, page.getpixel((0, 0)))
    box = ImageChops.difference(page, plain).convert("L").point(lambda v: 255 if v > TRIM_THRESHOLD else 0).getbbox()
    return page.crop(box) if box else page


def compile_crop(fig: Crop, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    with open(fig.image, "rb") as fh:
        picture = trimmed(fh.read())
    area = fr.area
    scale = min(area.w / picture.width, area.h / picture.height, MAX_UPSCALE)
    w, h = round(picture.width * scale), round(picture.height * scale)
    fitted = picture.resize((w, h), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    fitted.save(out, "PNG", compress_level=1)  # only resvg reads it: fast to write beats small
    box = Box(area.x + (area.w - w) / 2, area.y + (area.h - h) / 2, w, h)
    scene.prims.append(Prim("image", None, None, 0, rect=box, href=base64.b64encode(out.getvalue()).decode()))
    scene.blocks.append(("picture", box))
    scene.engine = f"textbook crop ×{scale:.2f}"
    scene.look = {"colour": "as printed", "outline": "none", "scale": round(scale, 2)}
    scene.picture_text_px = PRINTED_TEXT_PX * scale if fig.has_text else None


def _starts(size: float, tile: float) -> list[float]:
    """Where tiles of ``tile`` start along ``size``, overlapping by ``OVERLAP``, spread evenly to cover it."""
    if size <= tile:
        return [0.0]
    n = math.ceil((size - tile * OVERLAP) / (tile * (1 - OVERLAP)))
    return [i * (size - tile) / (n - 1) for i in range(n)]


def _png(image: Image.Image) -> str:
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=1)
    return base64.b64encode(out.getvalue()).decode()


def zoomed_pages(fig: Crop, title: str, target: Target) -> list[Scene] | None:
    """The crop at the scale that keeps its printed text at the target's minimum font, over a few overlapping pages,
    each titled with its place ("(2 of 3)", in the title, so no caption line takes the picture's room); None when that
    needs more than ``MAX_PAGES``, or one page is enough."""
    with open(fig.image, "rb") as fh:
        picture = trimmed(fh.read())
    zoom = min(target.picture_text_px / PRINTED_TEXT_PX * ZOOM_MARGIN, MAX_UPSCALE)
    area = frame(f"{title} ({MAX_PAGES} of {MAX_PAGES})", None, target).area  # the longest title a page gets
    tile_w, tile_h = area.w / zoom, area.h / zoom
    xs, ys = _starts(picture.width, tile_w), _starts(picture.height, tile_h)
    n = len(xs) * len(ys)
    if n > MAX_PAGES or n == 1:
        return None
    pages = []
    for i, (y, x) in enumerate(((y, x) for y in ys for x in xs), start=1):
        fr = frame(f"{title} ({i} of {n})", None, target)
        region = picture.crop((round(x), round(y), round(min(x + tile_w, picture.width)),
                               round(min(y + tile_h, picture.height))))
        w, h = round(region.width * zoom), round(region.height * zoom)
        box = Box(fr.area.x + (fr.area.w - w) / 2, fr.area.y + (fr.area.h - h) / 2, w, h)
        scene = Scene(target.width, target.height, texts=list(fr.texts))
        scene.prims.append(Prim("image", None, None, 0, rect=box,
                                href=_png(region.resize((w, h), Image.Resampling.LANCZOS))))
        scene.blocks.append(("picture", box))
        scene.engine = f"page {i} of {n}, textbook crop zoomed ×{zoom:.2f}"
        scene.look = {"colour": "as printed", "outline": "none", "scale": round(zoom, 2), "pages": n}
        scene.picture_text_px = PRINTED_TEXT_PX * zoom
        pages.append(scene)
    return pages
