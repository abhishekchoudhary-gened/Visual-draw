"""A scene as SVG (shapes in the crayon look from rough.js, text as real text), rasterised by resvg with only the theme's
font files (no system fonts, no browser), and the device's baseline JPEG: 4:2:0, sides in whole 16 px blocks.
"""

from __future__ import annotations

import io
from html import escape

import resvg_py
from PIL import Image

from visual_draw.draw.node import call
from visual_draw.draw.scene import Prim, Scene
from visual_draw.theme import Target, Theme


def _job(p: Prim) -> dict:
    job: dict = {"kind": p.kind, "stroke": p.stroke, "fill": p.fill, "width": p.width, "rough": p.rough}
    if p.fill_style:
        job["fillStyle"] = p.fill_style
    if p.kind in ("polygon", "path", "curve"):
        job["points"] = [list(pt) for pt in p.points]
    elif p.kind == "circle":
        job |= {"centre": list(p.centre), "r": p.r}
    elif p.kind == "rect" and p.rect:
        job |= {"x": p.rect.x, "y": p.rect.y, "w": p.rect.w, "h": p.rect.h}
    return job


def _shapes(scene: Scene, target: Target, theme: Theme) -> list[str]:
    """Every prim as SVG, in order. Dots stay exact circles; the rest go through rough.js in one worker call."""
    roughened = [p for p in scene.prims if p.kind not in ("dot", "image")]
    c = target.crayon
    style = {"roughness": c.roughness, "fillStyle": c.fill_style, "hachureGap": c.hachure_gap, "seed": theme.seed}
    paths = iter(call("paint.mjs", {"style": style, "prims": [_job(p) for p in roughened]})["paths"]) if roughened else iter(())
    out = []
    for p in scene.prims:
        if p.kind == "dot":
            out.append(f'<circle cx="{p.centre[0]:.2f}" cy="{p.centre[1]:.2f}" r="{p.r:.2f}" fill="{p.fill}"/>')
            continue
        if p.kind == "image" and p.rect:
            out.append(
                f'<image x="{p.rect.x:.2f}" y="{p.rect.y:.2f}" width="{p.rect.w:.2f}" height="{p.rect.h:.2f}" '
                f'href="data:image/png;base64,{p.href}"/>'
            )
            continue
        for path in next(paths):
            out.append(
                f'<path d="{path["d"]}" stroke="{path["stroke"]}" stroke-width="{path["strokeWidth"]:.2f}" '
                f'fill="{path["fill"]}" stroke-linecap="round" stroke-linejoin="round"/>'
            )
    return out


def to_svgs(scene: Scene, target: Target, theme: Theme) -> tuple[str, str]:
    """The picture, and the same picture without its text (for the check that no text sits on the drawing)."""
    ink = theme.colours["ink"]
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{scene.width}" height="{scene.height}" '
        f'viewBox="0 0 {scene.width} {scene.height}">',
        f'<rect width="100%" height="100%" fill="{theme.colours["paper"]}"/>',
        *_shapes(scene, target, theme),
    ]
    texts = []
    for t in scene.texts:
        weight = 700 if t.text.weight == "bold" else 400
        texts.append(
            f'<text x="{t.box.x:.2f}" y="{t.box.y + t.text.ascent:.2f}" font-family="{theme.font.family}" '
            f'font-weight="{weight}" font-size="{t.text.size_px}" fill="{ink}">{escape(t.text.text)}</text>'
        )
    return "\n".join([*head, *texts, "</svg>"]), "\n".join([*head, "</svg>"])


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
