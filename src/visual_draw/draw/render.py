"""A layout as SVG, rasterised by resvg with only the theme's font files (no system fonts, no browser), and the device's
baseline JPEG: 4:2:0 colour, sides in whole 16 px blocks, as the board's hardware decoder needs.
"""

from __future__ import annotations

import io
from html import escape

import resvg_py
from PIL import Image

from visual_draw.draw.layout import Layout
from visual_draw.draw.shapes import paint
from visual_draw.theme import Target, Theme


def to_svg(lay: Layout, target: Target, theme: Theme) -> str:
    c = theme.colours
    line = target.stroke_px["line"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{lay.width}" height="{lay.height}" '
        f'viewBox="0 0 {lay.width} {lay.height}">',
        f'<rect width="100%" height="100%" fill="{c["paper"]}"/>',
    ]
    for item in lay.items:
        parts.append(paint(item.geo, item.box.x, item.box.y, item.scale, c, line, (line, target.text_px["label"] * 0.3)))
    for t in lay.texts:
        weight = 700 if t.text.weight == "bold" else 400
        parts.append(
            f'<text x="{t.box.x:.2f}" y="{t.box.y + t.text.ascent:.2f}" font-family="{theme.font.family}" '
            f'font-weight="{weight}" font-size="{t.text.size_px}" fill="{c["ink"]}">{escape(t.text.text)}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def to_png(svg: str, theme: Theme) -> bytes:
    fonts = [str(theme.font.path("regular")), str(theme.font.path("bold"))]
    return bytes(
        resvg_py.svg_to_bytes(
            svg_string=svg, skip_system_fonts=True, font_files=fonts, font_family=theme.font.family,
            shape_rendering="geometric_precision", text_rendering="optimize_legibility",
        )
    )


def to_jpeg(png: bytes, target: Target) -> bytes:
    with Image.open(io.BytesIO(png)) as im:
        page = im.convert("RGB")
    if page.size != (target.width, target.height):
        raise ValueError(f"rendered {page.size}, expected {target.width}x{target.height}")
    out = io.BytesIO()
    page.save(out, "JPEG", quality=target.jpeg_quality, optimize=True, progressive=False, subsampling="4:2:0")
    return out.getvalue()
