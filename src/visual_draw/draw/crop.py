"""Crop layout: the textbook's own picture, not redrawn. Its empty margin is trimmed, and it is scaled to fit the area
left by the title and caption, centred, never enlarged past ``MAX_UPSCALE``.

A crop with printed words in it (``has_text``) must keep them readable. The crop comes from a page rendered
``PAGE_WIDTH_PX`` wide, where a figure's printed text is about ``PRINTED_TEXT_PX`` tall; shrunk by the fit, it must
stay at or above the target's smallest font. That is an estimate, the same for every crop, and the run reports it.
"""

from __future__ import annotations

import base64
import io

from PIL import Image, ImageChops

from visual_draw.draw.scene import Box, Frame, Prim, Scene
from visual_draw.draw.spec import Crop
from visual_draw.theme import Target, Theme

MAX_UPSCALE = 1.5
PAGE_WIDTH_PX = 1250
"""The width the backend renders a page at before cropping (``RAG_RENDER_WIDTH_PX``)."""
PRINTED_TEXT_PX = 19.0
"""About how tall a figure's printed text is on a page rendered ``PAGE_WIDTH_PX`` wide (9 pt type on A4)."""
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
