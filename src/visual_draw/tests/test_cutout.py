"""The cutout engine on synthetic pictures: no textbook images, no model."""

import io

import numpy as np
from PIL import Image, ImageDraw

from visual_draw.boxes import move_point, reference_box, tight_box
from visual_draw.draw.cutout import feasible, trace
from visual_draw.theme import load_theme


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _illustration(watermark: bool = False) -> bytes:
    """Two flat objects with irregular outlines on a plain page."""
    page = Image.new("RGB", (600, 400), (250, 249, 245))
    d = ImageDraw.Draw(page)
    d.polygon([(80, 300), (160, 80), (240, 300)], fill=(220, 60, 50), outline=(20, 20, 20))
    d.ellipse((330, 120, 520, 310), fill=(40, 120, 210), outline=(20, 20, 20))
    if watermark:
        d.text((250, 180), "not to be republished", fill=(225, 225, 225))
    return _png(page)


def _photo() -> bytes:
    """A framed, textured rectangle filling most of the page, like a photo."""
    rng = np.random.default_rng(1)
    page = np.full((400, 600, 3), 250, np.uint8)
    page[20:380, 20:580] = rng.integers(0, 255, (360, 560, 3), dtype=np.uint8)
    return _png(Image.fromarray(page))


def test_an_illustration_on_a_plain_page_can_be_cut_out_and_a_photo_cannot():
    assert feasible(_illustration()).ok
    photo = feasible(_photo())
    assert not photo.ok and "plain page" in photo.reason


def test_a_framed_photo_beside_white_space_is_not_cut_out():
    page = Image.new("RGB", (600, 400), (250, 249, 245))
    rng = np.random.default_rng(2)
    page.paste(Image.fromarray(rng.integers(0, 255, (250, 250, 3), dtype=np.uint8)), (40, 60))
    page.paste(Image.fromarray(rng.integers(0, 255, (250, 250, 3), dtype=np.uint8)), (320, 60))
    result = feasible(_png(page))
    assert not result.ok and "framed" in result.reason


def test_tracing_repaints_in_theme_hues_and_repeats_exactly():
    palette = load_theme().colours
    first = trace(_illustration(), palette)
    assert first.parts and len(first.objects) == 2
    assert {role for _, role, _ in first.parts} <= set(palette)
    assert trace(_illustration(), palette) == first  # the same picture, the same shapes


def test_a_faint_watermark_is_page_not_an_object():
    palette = load_theme().colours
    assert len(trace(_illustration(watermark=True), palette).objects) == 2


def test_a_point_moves_from_the_models_crop_to_the_learners_crop():
    box = (200, 300, 400, 700)
    assert move_point((0.5, 0.5), reference_box(box), tight_box(box)) == (0.5, 0.5)
    assert move_point((0.0, 0.0), reference_box(box), tight_box(box)) is None  # in the padding, outside the figure
