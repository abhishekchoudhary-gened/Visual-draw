import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from visual_draw.draw.checks import check
from visual_draw.draw.measure import measure
from visual_draw.draw.node import LAYOUT_DIR
from visual_draw.draw.pipeline import draw
from visual_draw.draw.scene import Box, PlacedText, Scene, segment_hits_box
from visual_draw.draw.shapes import _regular, geometry
from visual_draw.draw.spec import KochSnowflake, Polygon, SceneSpec
from visual_draw.examples import load_specs
from visual_draw.theme import load_theme

SPECS = load_specs()
SCHEMA = Path(__file__).resolve().parents[3] / "schema" / "scene-spec.v1.json"

pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (LAYOUT_DIR / "node_modules" / "@penrose").is_dir(),
    reason="the layout workers are not installed (cd layout && npm ci)",
)


def test_the_examples_cover_every_kind_a_model_can_write():
    assert {s.figure.kind for s in SPECS} == {"sequence", "structure", "diagram", "panels"}


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.id)
@pytest.mark.parametrize("screen", ["web", "device"])
def test_every_example_passes_every_check_on_both_screens(spec, screen):
    drawn = draw(spec, screen, load_theme())
    assert drawn.ok, [(c.name, c.detail) for c in drawn.checks if not c.ok] or drawn.error
    assert {c.name for c in drawn.checks} == {
        "text-bounds", "text-overlap", "block-overlap", "text-size", "text-on-drawing", "leader-crossing", "picture-text",
        "shape-size", "callout-target", "likeness", "repeatable",
    }


def test_the_device_image_is_a_baseline_jpeg_in_whole_16px_blocks():
    drawn = draw(SPECS[0], "device", load_theme())
    with Image.open(io.BytesIO(drawn.jpeg)) as im:
        assert im.format == "JPEG" and not im.info.get("progressive") and not im.info.get("progression")
        assert im.size == (320, 224)


def test_text_is_measured_with_the_themes_font():
    short, long = measure("K2", 14), measure("Quadrilateral", 14)
    assert 0 < short.width < long.width
    assert measure("Quadrilateral", 28).width == pytest.approx(2 * long.width)


def _blank_png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (320, 224), "white").save(out, "PNG")
    return out.getvalue()


def _scene(*texts: tuple[str, Box, float]) -> Scene:
    return Scene(320, 224, texts=[PlacedText(box, measure(t, size), "label") for t, box, size in texts])


def _results(scene: Scene, png: bytes | None = None) -> dict[str, bool]:
    return {c.name: c.ok for c in check(scene, load_theme().targets["device"], png or _blank_png())}


def test_the_checks_catch_overlapping_outside_and_shrunk_text():
    assert _results(_scene(("a", Box(10, 10, 50, 20), 14), ("b", Box(40, 15, 50, 20), 14)))["text-overlap"] is False
    assert _results(_scene(("a", Box(300, 10, 50, 20), 14)))["text-bounds"] is False
    # a 7 px font passes production's line-box rule (its box is 11 px tall) but not the font-size floor
    assert _results(_scene(("tiny", Box(10, 10, 20, 11), 7)))["text-size"] is False


def test_the_checks_catch_text_on_the_drawing_and_an_arrow_through_a_label():
    out = io.BytesIO()
    page = Image.new("RGB", (320, 224), "white")
    page.paste((0, 0, 0), (0, 100, 320, 104))  # a line across the page
    page.save(out, "PNG")
    assert _results(_scene(("on the line", Box(10, 92, 80, 20), 14)), out.getvalue())["text-on-drawing"] is False
    scene = _scene(("a", Box(10, 10, 30, 20), 14), ("b", Box(100, 10, 30, 20), 14))
    scene.leaders.append((0, (40, 20), (200, 20)))  # a's arrow runs through b
    assert _results(scene)["leader-crossing"] is False
    assert segment_hits_box((0, 0), (10, 10), Box(4, 4, 2, 2)) and not segment_hits_box((0, 0), (10, 0), Box(4, 4, 2, 2))


def test_a_regular_polygon_has_a_flat_bottom():
    bottom = sorted(_regular(5), key=lambda p: p[1])[-2:]
    assert bottom[0][1] == pytest.approx(bottom[1][1])
    assert len(geometry(Polygon(sides=7, colour="a")).fills[0][0]) == 7


def _spec(figure: dict) -> dict:
    return {"id": "x", "title": "x", "figure": figure,
            "source": {"book": "b", "pdf": "b.pdf", "pdf_page": 1, "crop": [0, 0, 1, 1]}}


def test_a_spec_cannot_carry_a_colour_a_position_or_a_dangling_reference():
    seq = {"kind": "sequence", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "#FF0000"}}]}
    with pytest.raises(ValueError):
        SceneSpec.model_validate(_spec(seq))
    seq = {"kind": "sequence", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "a"}, "x": 10}]}
    with pytest.raises(ValueError):
        SceneSpec.model_validate(_spec(seq))
    flow = {"kind": "structure", "nodes": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
            "edges": [{"source": "a", "target": "c"}]}
    with pytest.raises(ValueError):
        SceneSpec.model_validate(_spec(flow))


def test_the_checked_in_json_schema_matches_the_code():
    assert json.loads(SCHEMA.read_text()) == SceneSpec.model_json_schema(), "run: uv run vd schema"


def _picture(tmp_path, size=(600, 300)) -> str:
    page = Image.new("RGB", (size[0] + 80, size[1] + 80), "white")
    page.paste((200, 60, 60), (40, 40, 40 + size[0], 40 + size[1]))
    path = tmp_path / "crop.png"
    page.save(path)
    return str(path)


def test_a_crop_is_trimmed_fitted_and_drawn_on_both_screens(tmp_path):
    spec = SceneSpec.model_validate(_spec({"kind": "crop", "image": _picture(tmp_path)}) | {"title": "Synthetic crop"})
    for screen in ("web", "device"):
        drawn = draw(spec, screen, load_theme())
        assert drawn.ok, [(c.name, c.detail) for c in drawn.checks if not c.ok]
        assert drawn.engine.startswith("textbook crop")


def test_a_crop_whose_printed_text_would_shrink_too_far_fails(tmp_path):
    figure = {"kind": "crop", "image": _picture(tmp_path, (1400, 900)), "has_text": True}
    drawn = draw(SceneSpec.model_validate(_spec(figure)), "device", load_theme())
    assert "picture-text" in drawn.problems


def test_the_model_reply_must_match_its_decision():
    from visual_draw.draw.spec import SpecReplyParsed

    figure = json.dumps({"kind": "sequence", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "a"}}]})
    reply = SpecReplyParsed.model_validate(
        {"decision": "draw", "why": "w", "title": "t", "caption": None, "has_text": False, "figure": figure}
    ).reply()
    assert reply.figure.kind == "sequence"
    with pytest.raises(ValueError):  # a crop with a figure
        SpecReplyParsed.model_validate(
            {"decision": "crop", "why": "w", "title": "t", "caption": None, "has_text": False, "figure": figure}
        ).reply()
    with pytest.raises(ValueError):  # a figure that does not fit the schema goes back to the model
        SpecReplyParsed.model_validate(
            {"decision": "draw", "why": "w", "title": "t", "caption": None, "has_text": False,
             "figure": json.dumps({"kind": "sequence", "items": [{"shape": {"kind": "star"}}]})}
        )


def test_the_new_library_shapes_have_the_right_counts():
    from visual_draw.draw.spec import HexagonalDots, StackedSquares, StackedTriangles

    assert [len(geometry(HexagonalDots(rings=k, colour="a")).dots) for k in (1, 2, 3, 4)] == [1, 7, 19, 37]
    assert [len(geometry(KochSnowflake(steps=k)).outlines[0][0]) for k in range(4)] == [3, 12, 48, 192]
    assert len(geometry(StackedSquares(n=3)).segments) == 8  # 4 lines each way
    assert len(geometry(StackedTriangles(n=3)).segments) == 9  # 3 lines in each of 3 directions


def test_a_koch_snowflakes_new_points_face_outward():
    pts = geometry(KochSnowflake(steps=1)).outlines[0][0]
    cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    dist = lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2) ** 0.5  # noqa: E731
    corners, peaks = pts[0::4], pts[2::4]
    assert min(dist(p) for p in peaks) > max(dist(p) for p in pts[1::4])  # a peak is farther out than a side's third
    assert len(corners) == len(peaks) == 3


def test_panels_that_do_not_fit_become_one_page_each_and_each_is_checked():
    table = next(s for s in SPECS if s.id == "shape-sequences")
    drawn = draw(table, "device", load_theme())
    assert len(drawn.pages) == 5 and drawn.ok
    assert all(p.jpeg for p in drawn.pages)


def test_a_growing_sequence_is_judged_by_its_unit_and_a_shape_by_its_size():
    theme = load_theme()
    squares = next(s for s in SPECS if s.id == "shape-sequences").figure.panels[2].figure
    spec = SceneSpec.model_validate(_spec(squares.model_dump()))
    detail = next(c.detail for c in draw(spec, "device", theme).checks if c.name == "shape-size")
    assert detail.startswith("smallest unit")


def test_a_crop_whose_words_would_be_too_small_is_zoomed_over_readable_pages(tmp_path):
    from PIL import Image, ImageDraw

    from visual_draw.draw.crop import MAX_PAGES, PRINTED_TEXT_PX
    from visual_draw.draw.pipeline import draw
    from visual_draw.draw.spec import SceneSpec

    page = Image.new("RGB", (900, 300), "white")
    d = ImageDraw.Draw(page)
    d.rectangle((5, 5, 895, 295), outline="black", width=3)
    for row in range(5):
        d.text((20, 20 + row * 55), "SYNTHETIC printed words " * 4, fill="black")
    path = tmp_path / "box.png"
    page.save(path)
    spec = SceneSpec(id="synthetic", title="Synthetic", figure={"kind": "crop", "image": str(path), "has_text": True},
                     source={"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0, 0, 1, 1)})
    theme = load_theme()
    device = draw(spec, "device", theme, verify=False)
    assert device.ok and 1 < len(device.pages) <= MAX_PAGES, device.problems
    assert "zoomed" in device.engine
    assert PRINTED_TEXT_PX * float(device.engine.rsplit("×", 1)[1]) >= theme.targets["device"].min_font_px
    assert len(draw(spec, "web", theme, verify=False).pages) == 1  # the web has room for it at a readable size
