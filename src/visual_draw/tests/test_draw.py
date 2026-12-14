import io
import shutil

import pytest
from PIL import Image

from visual_draw.draw.checks import check
from visual_draw.draw.layout import LAYOUT_DIR, Box, Layout, PlacedText
from visual_draw.draw.measure import measure
from visual_draw.draw.pipeline import draw
from visual_draw.draw.shapes import _regular, geometry
from visual_draw.draw.spec import FigureSpec, Polygon
from visual_draw.spike import load_specs
from visual_draw.theme import load_theme

SPECS = load_specs()
needs_penrose = pytest.mark.skipif(
    not shutil.which("node") or not (LAYOUT_DIR / "node_modules" / "@penrose").is_dir(),
    reason="the layout worker is not installed (cd layout && npm ci)",
)


def test_there_are_five_spike_specs():
    assert len(SPECS) == 5


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.id)
@pytest.mark.parametrize("screen", ["web", "device"])
def test_every_spike_figure_passes_every_check_on_both_screens(spec, screen):
    drawn = draw(spec, screen, load_theme(), "grid")
    assert drawn.ok, drawn.problems
    assert {c.name for c in drawn.checks} == {"text-bounds", "text-overlap", "shape-overlap", "text-size", "repeatable"}


@needs_penrose
def test_penrose_seeded_from_the_grid_passes_and_repeats():
    spec = next(s for s in SPECS if s.id == "regular-polygons")  # the densest labels
    drawn = draw(spec, "device", load_theme(), "penrose")
    assert drawn.ok, drawn.problems


def test_the_device_image_is_a_baseline_jpeg_in_whole_16px_blocks():
    drawn = draw(SPECS[0], "device", load_theme(), "grid")
    with Image.open(io.BytesIO(drawn.jpeg)) as im:
        assert im.format == "JPEG" and not im.info.get("progressive") and not im.info.get("progression")
        assert im.size == (320, 224) and im.size[0] % 16 == 0 and im.size[1] % 16 == 0


def test_text_is_measured_with_the_themes_font():
    short, long = measure("K2", 14), measure("Quadrilateral", 14)
    assert 0 < short.width < long.width
    assert measure("Quadrilateral", 28).width == pytest.approx(2 * long.width)
    assert long.height > 14  # the font's line box is taller than its size


def _layout(*texts: tuple[str, Box]) -> Layout:
    placed = tuple(PlacedText(box, measure(t, 14), "label") for t, box in texts)
    return Layout(320, 224, (), placed, 1, 0)


def test_the_checks_catch_overlapping_and_outside_text():
    device = load_theme().targets["device"]
    results = {c.name: c.ok for c in check(_layout(("a", Box(10, 10, 50, 20)), ("b", Box(40, 15, 50, 20))), device)}
    assert results["text-overlap"] is False
    results = {c.name: c.ok for c in check(_layout(("a", Box(300, 10, 50, 20)),), device)}
    assert results["text-bounds"] is False


def test_a_regular_polygon_has_a_flat_bottom():
    pts = _regular(5)
    bottom = sorted(pts, key=lambda p: p[1])[-2:]
    assert bottom[0][1] == pytest.approx(bottom[1][1])
    assert len(geometry(Polygon(sides=7, colour="a")).fills[0][0]) == 7


def test_a_spec_cannot_carry_a_colour_or_a_size():
    with pytest.raises(ValueError):
        FigureSpec.model_validate(
            {"id": "x", "title": "x", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "#FF0000"}}],
             "source": {"book": "b", "pdf_page": 1, "crop": [0, 0, 1, 1]}}
        )
    with pytest.raises(ValueError):
        FigureSpec.model_validate(
            {"id": "x", "title": "x", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "a"}, "x": 10}],
             "source": {"book": "b", "pdf_page": 1, "crop": [0, 0, 1, 1]}}
        )
