import pytest
from pydantic import ValidationError

from visual_draw.theme import Target, load_theme


def test_the_shipped_theme_loads_and_its_fonts_exist():
    theme = load_theme()
    assert theme.font.path("regular").is_file() and theme.font.path("bold").is_file()
    assert set(theme.targets) == {"web", "device"}


def test_the_device_target_matches_the_boards_picture_box():
    """320x230 rounded down to whole 16 px blocks, as the production device profile does."""
    device = load_theme().targets["device"]
    assert (device.width, device.height, device.align) == (320, 224, 16)
    assert device.min_text_px == 9 and device.formats == ("jpeg",)


def _target(**changes):
    base = dict(
        width=320, height=224, margin=4, formats=("jpeg",), min_text_px=9, min_font_px=10, min_shape_px=28, min_unit_px=10, align=16, jpeg_quality=85,
        text_px={"title": 18, "label": 14, "small": 12, "caption": 13}, stroke_px={"outline": 2, "line": 1.5},
        crayon={"roughness": 0.35, "fill_style": "solid", "hachure_gap": 4},
    )
    return Target(**(base | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"width": 321},  # not whole blocks
        {"text_px": {"title": 18, "label": 14, "small": 8, "caption": 13}},  # below the readable minimum
        {"text_px": {"title": 18, "label": 14}},  # a role without a size
        {"jpeg_quality": None},  # makes a JPEG without a quality
    ],
)
def test_an_inconsistent_target_is_refused(changes):
    with pytest.raises(ValidationError):
        _target(**changes)
