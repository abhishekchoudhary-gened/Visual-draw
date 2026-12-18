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


def _lab(hex_colour: str) -> np.ndarray:
    import cv2

    rgb = np.array([[[int(hex_colour[i : i + 2], 16) for i in (5, 3, 1)]]], np.float32) / 255
    return cv2.cvtColor(rgb, cv2.COLOR_BGR2LAB)[0, 0]


def test_colours_take_the_nearest_swatch_of_the_larger_palette_so_pink_stays_pink():
    theme = load_theme()
    page = Image.new("RGB", (600, 400), (250, 249, 245))
    d = ImageDraw.Draw(page)
    d.regular_polygon((170, 200, 110), 9, fill=(236, 80, 154))  # pink
    d.regular_polygon((430, 200, 110), 3, fill=(130, 96, 168))  # a muted purple
    traced = trace(_png(page), theme.colours, swatches=list(theme.cutout.palette))
    colours = sorted((_lab(h) for _, _, h in traced.parts), key=lambda c: -c[1])
    pink, purple = colours[0], colours[-1]
    assert pink[1] > 40 and pink[2] < 10  # still pink: strongly red-magenta, not orange-red
    assert purple[2] < -15 and purple[1] > 10  # still purple, not blue
    assert traced.shift < 8  # each area within a few units of its own colour


def test_printed_shapes_become_exact_shapes():
    page = Image.new("RGB", (900, 400), (250, 249, 245))
    d = ImageDraw.Draw(page)
    d.polygon([(60, 330), (150, 80), (240, 330)], fill=(130, 96, 168))  # triangle
    d.rectangle((300, 120, 420, 300), fill=(40, 120, 210))  # rectangle
    d.ellipse((480, 120, 660, 300), fill=(240, 180, 30))  # circle
    d.regular_polygon((780, 210, 95), 8, fill=(240, 110, 40))  # octagon: not taken for a circle
    traced = trace(_png(page), load_theme().colours)
    assert traced.kinds.get("free", 0) == 0, traced.kinds
    sides = sorted(len(p) for p, _, _ in traced.parts)
    assert sides[:3] == [3, 4, 8] and sides[-1] >= 24, sides  # the circle is drawn round


def test_a_cutout_unlike_its_picture_fails_its_likeness_check(tmp_path):
    from visual_draw.draw.pipeline import draw
    from visual_draw.draw.spec import Cutout, SceneSpec

    path = tmp_path / "shapes.png"
    path.write_bytes(_illustration())
    spec = SceneSpec(id="synthetic", title="Synthetic",
                     source={"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0, 0, 1, 1)},
                     figure=Cutout(image=str(path)))
    theme = load_theme()
    checks = {c.name: c for c in draw(spec, "web", theme, verify=False).checks}
    assert checks["likeness"].ok, checks["likeness"].detail
    strict = theme.model_copy(update={"cutout": theme.cutout.model_copy(update={"max_colour_difference": 0.5})})
    failed = {c.name: c for c in draw(spec, "web", strict, verify=False).checks}["likeness"]
    assert not failed.ok and "apart" in failed.detail


def test_a_matchstick_frame_is_rebuilt_with_its_inside_left_white_and_round_heads():
    theme = load_theme()
    page = Image.new("RGB", (600, 500), (250, 249, 245))
    d = ImageDraw.Draw(page)
    corners = [(300, 60), (520, 440), (80, 440)]
    for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
        d.line([a, b], fill=(225, 175, 90), width=14)
    for x, y in corners:
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=(80, 40, 35))
    traced = trace(_png(page), theme.colours, swatches=list(theme.cutout.palette))
    overlap, colour_difference = traced.likeness
    assert overlap > 0.95 and colour_difference < 10  # drawn over each other, the areas rebuild the picture
    assert traced.kinds.get("ellipse", 0) + traced.kinds.get("circle", 0) == 3  # the heads are round


def test_printed_letters_beside_a_picture_are_not_cut_out():
    from PIL import ImageFont

    page = Image.new("RGB", (900, 500), (250, 249, 245))
    d = ImageDraw.Draw(page)
    d.ellipse((80, 80, 420, 420), fill=(40, 120, 210))
    d.text((560, 220), "Nose", fill=(20, 20, 20), font=ImageFont.load_default(size=36))
    traced = trace(_png(page), load_theme().colours)
    assert all(max(x for x, _ in p) < 450 for p, _, _ in traced.parts)


def test_each_object_has_its_own_silhouette():
    traced = trace(_illustration(), load_theme().colours)
    assert traced.silhouettes and len(traced.silhouettes) == len(traced.objects)
    assert all(len(s) >= 3 for s in traced.silhouettes)


def test_a_cutout_is_inked_and_says_so(tmp_path):
    from visual_draw.draw.pipeline import draw
    from visual_draw.draw.spec import Cutout, SceneSpec

    path = tmp_path / "kite.png"
    path.write_bytes(_kite_like(arrow=False))
    spec = SceneSpec(id="synthetic", title="Synthetic",
                     source={"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0, 0, 1, 1)},
                     figure=Cutout(image=str(path)))
    theme = load_theme()
    assert theme.cutout.outline and theme.cutout.palette
    for screen in ("web", "device"):
        drawn = draw(spec, screen, theme, verify=False)
        assert drawn.ok, drawn.problems
        assert drawn.look["outline"] == "ink" and drawn.look["outlined"] >= 1
    bare = draw(spec, "web", theme.model_copy(update={"cutout": theme.cutout.model_copy(update={"outline": False,
                                                                                               "part_lines": 0})}),
                verify=False)
    assert bare.look["outline"] == "none"


def test_the_sharp_copy_is_the_tight_box_rendered_again_bigger(tmp_path):
    from visual_draw.sharp import MAX_SCALE, sharp_picture

    page = Image.new("RGB", (595, 842), (255, 255, 255))
    ImageDraw.Draw(page).rectangle((119, 168, 178, 252), fill=(40, 120, 210))  # a small figure
    pdf = tmp_path / "chapter.pdf"
    page.save(pdf, "PDF", resolution=72)
    box = (150, 150, 350, 350)  # ymin, xmin, ymax, xmax on a 0-1000 page: around the figure
    out = sharp_picture(pdf, 1, box, tmp_path / "sharp.png")
    with Image.open(out) as im:
        # far bigger than the page image's crop (a 1250 px page: ~100 px); a figure this small hits the scale cap
        assert max(im.size) >= min(1400, 0.2 * 842 * MAX_SCALE) - 2
        rgb = np.array(im.convert("RGB")).astype(int)
        figure = (rgb[..., 2] > 150) & (rgb[..., 0] < 100)
        assert 0.1 < figure.mean() < 0.9  # the figure is in it, with page around it
    assert sharp_picture(tmp_path / "missing.pdf", 1, box, tmp_path / "x.png") is None
    assert sharp_picture(pdf, 9, box, tmp_path / "x.png") is None
