"""What keeps drawing cheap: one Node worker reused across calls, labels placed without a solver when the simple
column already keeps every rule, and Penrose only when it does not."""

import shutil

import pytest

from visual_draw.draw import diagram, node
from visual_draw.draw.pipeline import draw
from visual_draw.draw.scene import Box
from visual_draw.draw.spec import SceneSpec
from visual_draw.theme import load_theme

pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (node.LAYOUT_DIR / "node_modules" / "@penrose").is_dir(),
    reason="the layout worker is not installed (cd layout && npm ci)",
)

PAINT = {"style": {"roughness": 1, "fillStyle": "hachure", "hachureGap": 8, "seed": 7},
         "prims": [{"kind": "rect", "x": 0, "y": 0, "w": 10, "h": 10, "stroke": "#000000", "fill": None, "width": 2}]}


def test_one_worker_serves_every_call_until_it_is_stopped():
    node.stop()
    first = node.call("paint", PAINT)
    pid = node._proc.pid  # noqa: SLF001
    assert node.call("paint", PAINT) == first  # the same job, the same paths
    assert node._proc.pid == pid  # noqa: SLF001 - no new process per call
    node.stop()
    assert node._proc is None  # noqa: SLF001
    assert node.call("paint", PAINT) == first  # a fresh worker answers the same


def test_a_bad_job_is_an_error_and_the_worker_goes_on():
    with pytest.raises(node.WorkerError, match="unknown task"):
        node.call("teleport", {})
    assert node.call("paint", PAINT)["ok"]


def test_labels_that_crowd_each_other_or_a_part_are_not_clear():
    area, pad = Box(0, 0, 300, 200), 4
    apart = {0: Box(10, 10, 50, 20), 1: Box(10, 60, 50, 20)}
    assert diagram._clear(apart, [], area, pad)  # noqa: SLF001
    assert not diagram._clear({0: Box(10, 10, 50, 20), 1: Box(10, 32, 50, 20)}, [], area, pad)  # noqa: SLF001
    square = [("Polygon", [(100, 0), (200, 0), (200, 100), (100, 100)])]
    assert not diagram._clear({0: Box(120, 30, 40, 20)}, square, area, pad)  # inside the part  # noqa: SLF001
    assert not diagram._clear({0: Box(60, 30, 38, 20)}, square, area, pad)  # within the pad of its edge  # noqa: SLF001
    assert diagram._clear({0: Box(20, 30, 40, 20)}, square, area, pad)  # noqa: SLF001
    assert not diagram._clear({0: Box(280, 30, 40, 20)}, [], area, pad)  # off the area  # noqa: SLF001


def _labelled_square(callouts: list[dict]) -> SceneSpec:
    return SceneSpec.model_validate({
        "id": "synthetic-square", "title": "Synthetic square",
        "source": {"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": [0, 0, 1, 1]},
        "figure": {"kind": "diagram", "parts": [{"id": "sq", "shape": {"kind": "polygon",
                   "points": [[0, 0], [10, 0], [10, 10], [0, 10]]}, "stroke": "ink", "fill": "a"}],
                   "callouts": callouts},
    })


def test_a_few_labels_sit_beside_the_drawing_with_no_solver():
    spec = _labelled_square([{"text": "Corner", "part": "sq", "at": [0, 0]},
                             {"text": "Side", "part": "sq", "at": [10, 5]}])
    for screen in ("web", "device"):
        drawn = draw(spec, screen, load_theme())
        assert drawn.ok, drawn.problems
        assert drawn.engine == "labels beside" and drawn.solver_ms == 0


def test_labels_too_many_for_the_column_go_to_penrose(monkeypatch):
    asked = []
    real = diagram._penrose  # noqa: SLF001

    def spy(*args, **kwargs):
        asked.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(diagram, "_penrose", spy)
    callouts = [{"text": f"Point {i}", "part": "sq", "at": [0, i * 0.5]} for i in range(12)]
    drawn = draw(_labelled_square(callouts), "device", load_theme(), verify=False)
    assert asked and drawn.engine == "penrose (labels)"
