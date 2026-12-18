"""The kinds that mix words and pictures: text boxes, mind maps and picture cards. SYNTHETIC words and pictures only."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from visual_draw.boxes import move_region
from visual_draw.draw.pipeline import draw
from visual_draw.draw.scene import wrap
from visual_draw.draw.spec import MindMap, SceneSpec, SpecReply
from visual_draw.routes import with_picture
from visual_draw.theme import load_theme

SOURCE = {"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0, 0, 1, 1)}
LONG = [
    "SYNTHETIC when it is eaten (at breakfast/during break/after school)",
    "SYNTHETIC taste (sweet/sour/salty/bitter/creamy/spicy)",
    "SYNTHETIC colour of the outer covering and inside (green/yellow/white/brown/black)",
    "SYNTHETIC smell (fruity/strong/bad/sweet/fresh)",
    "SYNTHETIC how the outer covering feels (soft/hard/smooth/silky/rough/sticky)",
    "SYNTHETIC healthy because (gives energy/rich in vitamins/filling/good for skin)",
]


@pytest.fixture
def picture(tmp_path: Path) -> str:
    """Four round objects in a row, and a triangle under them, on a plain page."""
    page = Image.new("RGB", (800, 500), (250, 249, 245))
    d = ImageDraw.Draw(page)
    for i, colour in enumerate([(220, 60, 50), (40, 120, 210), (60, 160, 80), (240, 180, 40)]):
        d.ellipse((40 + i * 190, 60, 180 + i * 190, 200), fill=colour, outline=(20, 20, 20), width=3)
    d.polygon([(330, 300), (470, 300), (400, 460)], fill=(240, 150, 40), outline=(20, 20, 20))
    path = tmp_path / "picture.png"
    page.save(path)
    return str(path)


def _draw(figure: dict, screen: str, title: str = "SYNTHETIC figure"):
    return draw(SceneSpec(id="synthetic", title=title, source=SOURCE, figure=figure), screen, load_theme(), verify=False)


def test_a_line_breaks_after_a_slash_without_adding_a_space():
    lines = [line.text for line in wrap("taste (sweet/sour/salty/bitter/creamy/spicy)", 14, 90)]
    assert len(lines) > 1 and "".join(lines).replace(" ", "") == "taste(sweet/sour/salty/bitter/creamy/spicy)"


def test_a_text_box_keeps_every_word_on_both_screens():
    paragraphs = ["SYNTHETIC first sentence of a printed box, long enough to wrap on a small screen.", "SYNTHETIC two."]
    for screen in ("web", "device"):
        drawn = _draw({"kind": "text_box", "heading": "SYNTHETIC note", "paragraphs": paragraphs}, screen)
        assert drawn.ok, drawn.problems
        assert drawn.engine.startswith("text box")


def test_a_text_box_too_long_for_the_device_does_not_fit():
    paragraphs = [("SYNTHETIC " + "word " * 80)[:400]] * 8
    drawn = _draw({"kind": "text_box", "paragraphs": paragraphs}, "device")
    assert not drawn.ok and "readable size" in drawn.error


def test_a_mind_map_with_its_picture_at_the_centre(picture):
    figure = {"kind": "mind_map", "picture": (0.38, 0.56, 0.62, 0.96), "image": picture,
              "branches": ["Alpha", "Beta box", "Gamma", "Delta words", "Epsilon", "Zeta"]}
    for screen in ("web", "device"):
        drawn = _draw(figure, screen)
        assert drawn.ok and len(drawn.pages) == 1, drawn.problems
        assert "centre cutout" in drawn.engine


def test_a_mind_map_too_wordy_for_one_screen_goes_over_pages_with_every_box(picture):
    figure = {"kind": "mind_map", "picture": (0.38, 0.56, 0.62, 0.96), "image": picture, "branches": LONG}
    web, device = _draw(figure, "web"), _draw(figure, "device")
    assert web.ok and len(web.pages) == 1, web.problems
    assert device.ok and len(device.pages) >= 2, device.problems
    assert device.engine.startswith(f"{len(device.pages)} pages")


def test_a_mind_map_has_words_or_a_picture_at_its_centre():
    with pytest.raises(ValueError):
        MindMap(centre="SYNTHETIC", picture=(0, 0, 1, 1), branches=["a", "b"])
    with pytest.raises(ValueError):
        MindMap(branches=["a", "b"])


def test_cards_are_cut_out_one_by_one_with_their_labels(picture):
    cards = [{"picture": (0.03 + i * 0.2375, 0.1, 0.24 + i * 0.2375, 0.42), "label": label}
             for i, label in enumerate(["red", "blue", "green", "yellow"])]
    for screen in ("web", "device"):
        drawn = _draw({"kind": "cards", "image": picture, "cards": cards}, screen)
        assert drawn.ok, drawn.problems
        assert drawn.look["cut_out"] == 4 and drawn.look["outline"] == "ink"


def test_cards_and_a_text_box_can_be_panels(picture):
    figure = {"kind": "panels", "panels": [
        {"figure": {"kind": "cards", "image": picture, "cards": [{"picture": (0.03, 0.1, 0.24, 0.42)}]}},
        {"figure": {"kind": "text_box", "paragraphs": ["SYNTHETIC information beside the picture."]}},
    ]}
    assert _draw(figure, "web").ok


def test_regions_move_from_the_models_crop_to_the_tight_one_and_get_the_picture(tmp_path):
    reference, tight = (0.0, 0.0, 1.0, 1.0), (0.1, 0.2, 0.9, 0.6)  # (top, left, bottom, right), as boxes.py
    assert move_region((0.2, 0.1, 0.6, 0.9), reference, tight) == pytest.approx((0.0, 0.0, 1.0, 1.0))
    reply = SpecReply.model_validate({
        "decision": "draw", "why": "SYNTHETIC", "title": "SYNTHETIC", "figure": {
            "kind": "cards", "cards": [{"picture": (0.3, 0.3, 0.5, 0.5)}]}})
    crops = [{"box": (100, 100, 900, 900)}]
    moved = with_picture(reply.figure, crops, tmp_path / "picture.png")
    assert moved.image.endswith("picture.png")
    assert with_picture(reply.figure, crops * 2, tmp_path / "picture.png") is None  # two crops: no single picture
