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


def _kite_like(arrow: bool = True) -> bytes:
    """A flat object, a thin curved string leaving it, and (optionally) a printed label arrow: a thin straight
    horizontal line with a head, standing on the page."""
    page = Image.new("RGB", (600, 400), (250, 249, 245))
    d = ImageDraw.Draw(page)
    d.polygon([(150, 60), (240, 160), (150, 260), (60, 160)], fill=(220, 60, 50))
    d.line([(240, 160), (300, 220), (330, 300), (420, 360)], fill=(60, 60, 60), width=2, joint="curve")
    if arrow:
        d.line([(420, 120), (560, 120)], fill=(30, 30, 30), width=2)
        d.polygon([(420, 120), (432, 114), (432, 126)], fill=(30, 30, 30))
    return _png(page)


def _ink_near(traced, x: float, y: float, r: float = 6) -> bool:
    import cv2 as _cv2

    return any(_cv2.pointPolygonTest(np.array(p, np.float32), (x, y), True) >= -r for p, _, _ in traced.parts)


def test_a_thin_curved_string_is_kept_and_a_printed_arrow_is_dropped_only_from_a_labelled_picture():
    palette = load_theme().colours
    traced = trace(_kite_like(), palette, drop_arrows=True)
    assert _ink_near(traced, 300, 220)  # on the string
    assert not _ink_near(traced, 500, 120)  # where the printed arrow was
    unlabelled = trace(_kite_like(), palette)  # no labels: a straight bar may be a pen, and stays
    assert _ink_near(unlabelled, 300, 220) and _ink_near(unlabelled, 500, 120)
    # the string is not part of the object's outline: labels may sit beside it
    assert all(max(x for x, _ in hull) < 260 for hull in traced.objects)


def test_a_callout_off_the_drawing_moves_onto_the_nearest_part_or_fails_its_check(tmp_path):
    from visual_draw.draw.pipeline import draw
    from visual_draw.draw.spec import Cutout, SceneSpec

    path = tmp_path / "kite.png"
    path.write_bytes(_kite_like(arrow=False))

    def drawn(at):
        spec = SceneSpec(id="synthetic", title="Synthetic", source={
            "book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0, 0, 1, 1)},
            figure=Cutout(image=str(path), callouts=({"text": "Corner", "at": at},)))
        return {c.name: c for c in draw(spec, "web", load_theme(), verify=False).checks}["callout-target"]

    assert drawn((153 / 600, 50 / 400)).ok  # just above the top corner: moved onto it
    missed = drawn((560 / 600, 60 / 400))  # empty page, far from everything
    assert not missed.ok and "Corner" in missed.detail
