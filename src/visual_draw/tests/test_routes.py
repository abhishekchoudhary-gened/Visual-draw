"""Routes: the model's choice, the fallback ladder, a reviewer's override (API included), and the callouts' move from
the picture the model saw to the one cut out. Synthetic pictures and replies only: no textbook, no model."""

import json
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from visual_draw import routes
from visual_draw.app import create_app
from visual_draw.draw.spec import SpecReply
from visual_draw.runs import FigureResult, Run, TargetResult, load_run, save_run
from visual_draw.tests.test_cutout import _illustration, _photo
from visual_draw.theme import load_theme

SEQUENCE = {"kind": "sequence", "items": [{"shape": {"kind": "polygon", "sides": 3, "colour": "a"}, "label": "3"}]}


def _reply(decision: str, **extra) -> SpecReply:
    figure = SEQUENCE if decision == "draw" else None
    return SpecReply.model_validate({"decision": decision, "why": "synthetic", "title": "Synthetic", "figure": figure,
                                     **extra})


@dataclass
class _Drawn:
    ok: bool
    problems: list[str] = field(default_factory=list)


def _fake_drawing(monkeypatch, failing: set[str]) -> list[str]:
    """Drawing replaced: a route in ``failing`` fails a check on both screens. Returns the kinds drawn, in order."""
    tried: list[str] = []

    def fake_draw(spec, target, theme, verify=True):
        if target == "web":
            tried.append(spec.figure.kind)
        bad = spec.figure.kind in failing
        return _Drawn(not bad, ["text-size"] if bad else [])

    monkeypatch.setattr(routes, "draw", fake_draw)
    monkeypatch.setattr(routes, "save_drawn", lambda d, fig_dir, data_dir: TargetResult(ok=d.ok, problems=d.problems))
    return tried


def _choose(tmp_path, reply, picture: bytes, forced=None):
    path = tmp_path / "picture.png"
    path.write_bytes(picture)
    crops = [{"box": [100, 100, 500, 900]}]
    base = {"id": "synthetic", "title": "Synthetic",
            "source": {"book": "Synthetic", "pdf": "x.pdf", "pdf_page": 1, "crop": (0.1, 0.1, 0.9, 0.5)}}
    return routes.choose(reply, crops, path, base, tmp_path, tmp_path, load_theme(), forced)


def test_the_ladder_starts_at_the_models_choice_and_a_reviewer_route_stands_alone():
    assert routes.ladder("draw") == ("draw", "cutout", "crop")
    assert routes.ladder("cutout") == ("cutout", "crop")
    assert routes.ladder("crop") == ("crop",)
    assert routes.ladder("draw", forced="cutout") == ("cutout",)


def test_a_draw_that_fails_falls_back_to_a_cutout_then_to_the_textbook_picture(tmp_path, monkeypatch):
    tried = _fake_drawing(monkeypatch, failing={"sequence"})
    chosen = _choose(tmp_path, _reply("draw"), _illustration())
    assert chosen.route == "cutout" and tried == ["sequence", "cutout"]
    assert [(a.route, a.ok) for a in chosen.attempts] == [("draw", False), ("cutout", True)]
    assert "text-size" in chosen.attempts[0].why

    tried = _fake_drawing(monkeypatch, failing={"sequence", "cutout"})
    chosen = _choose(tmp_path, _reply("draw"), _illustration())
    assert chosen.route == "crop" and tried == ["sequence", "cutout", "crop"]


def test_a_picture_that_cannot_be_cut_out_is_not_tried_as_a_cutout(tmp_path, monkeypatch):
    tried = _fake_drawing(monkeypatch, failing=set())
    chosen = _choose(tmp_path, _reply("cutout"), _photo())
    assert chosen.route == "crop" and tried == ["crop"]
    assert chosen.attempts[0].route == "cutout" and "cannot be cut out" in chosen.attempts[0].why


def test_when_every_route_fails_the_textbook_picture_is_kept_with_its_failing_checks(tmp_path, monkeypatch):
    _fake_drawing(monkeypatch, failing={"sequence", "cutout", "crop"})
    chosen = _choose(tmp_path, _reply("draw"), _illustration())
    assert chosen.route == "crop" and not chosen.results["web"].ok and len(chosen.attempts) == 3


def test_a_reviewer_route_is_tried_alone_even_when_it_fails_or_the_gate_says_no(tmp_path, monkeypatch):
    tried = _fake_drawing(monkeypatch, failing={"cutout"})
    chosen = _choose(tmp_path, _reply("crop"), _photo(), forced="cutout")
    assert chosen.route == "cutout" and tried == ["cutout"] and not chosen.attempts[0].ok


def test_callouts_move_from_the_padded_crop_to_the_tight_one_and_only_for_one_crop():
    box = [100, 100, 500, 900]  # ymin, xmin, ymax, xmax on a 0-1000 page
    reply = _reply("cutout", callouts=[{"text": "Middle", "at": (0.5, 0.5)}, {"text": "Margin", "at": (0.01, 0.01)}])
    kept, dropped = routes.callouts_for(reply, [{"box": box}])
    assert [c.text for c in kept] == ["Middle"] and dropped == 1
    assert kept[0].at == pytest.approx((0.5, 0.5), abs=0.01)  # the middle stays the middle
    assert routes.callouts_for(reply, [{"box": box}, {"box": box}]) == ([], 2)
    assert routes.callouts_for(_reply("crop"), [{"box": box}]) == ([], 0)


# ---------- the reviewer's route, through the API ----------


def _run_with_answers(tmp_path, reply: dict) -> str:
    run_id = "synthetic-run"
    root = tmp_path / "runs" / run_id
    (root / "extract").mkdir(parents=True)
    (root / "specs").mkdir()
    (root / "extract" / "f.png").write_bytes(_illustration())
    (root / "extract" / "result.json").write_text(json.dumps({"groups": [{
        "id": "1.1:g0", "crops": [{"file": "f.png", "tight_file": "f.png", "pdf_page": 1, "box": [100, 100, 500, 900]}],
    }]}))
    (root / "specs" / "specs.json").write_text(json.dumps({"figures": [{"id": "1.1:g0", "reply": reply}]}))
    save_run(tmp_path, Run(
        id=run_id, chapter="Synthetic", created_at="2026-12-17T00:00:00Z", stage="checks", finished=True,
        source={"pdf_file": "x.pdf"},
        figures=[FigureResult(id="1.1:g0", title="Synthetic", source="PDF page 1", stage="checks", ok=False,
                              selected=True, decision=reply["decision"])],
    ))
    return run_id


def test_a_reviewer_route_redraws_the_figure_and_is_kept_for_the_run(tmp_path):
    reply = _reply("crop").model_dump(mode="json")
    run_id = _run_with_answers(tmp_path, reply)
    client = TestClient(create_app(tmp_path, start_runs=False))
    url = f"/api/runs/{run_id}/figures/1.1:g0/route"

    res = client.post(url, json={"route": "cutout"})
    assert res.status_code == 200, res.text
    figure = res.json()
    assert figure["route"] == "cutout" and figure["reviewer_route"] == "cutout" and figure["kind"] == "cutout"
    assert set(figure["results"]) == {"web", "device"}
    assert json.loads((tmp_path / "runs" / run_id / "overrides.json").read_text()) == {"1.1:g0": "cutout"}
    assert load_run(tmp_path, run_id).figures[0].route == "cutout"

    back = client.post(url, json={"route": None}).json()
    assert back["route"] == "crop" and back["reviewer_route"] is None
    assert json.loads((tmp_path / "runs" / run_id / "overrides.json").read_text()) == {}


def test_a_route_that_needs_the_model_or_a_figure_that_does_not_exist_is_refused(tmp_path):
    run_id = _run_with_answers(tmp_path, _reply("crop").model_dump(mode="json"))
    client = TestClient(create_app(tmp_path, start_runs=False))
    res = client.post(f"/api/runs/{run_id}/figures/1.1:g0/route", json={"route": "draw"})
    assert res.status_code == 409 and "model call" in res.json()["detail"]
    assert client.post(f"/api/runs/{run_id}/figures/9.9:g9/route", json={"route": "crop"}).status_code == 404
    assert client.post("/api/runs/nope/figures/1.1:g0/route", json={"route": "crop"}).status_code == 404
    assert client.post(f"/api/runs/{run_id}/figures/1.1:g0/route", json={"route": "paint"}).status_code == 422


def _fake_screens(monkeypatch, failing: set[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drawing replaced: (kind, screen) in ``failing`` fails a check there. Returns what was drawn, in order."""
    tried: list[tuple[str, str]] = []

    def fake_draw(spec, target, theme, verify=True):
        tried.append((spec.figure.kind, target))
        bad = (spec.figure.kind, target) in failing
        return _Drawn(not bad, ["picture-text"] if bad else [])

    monkeypatch.setattr(routes, "draw", fake_draw)
    monkeypatch.setattr(routes, "save_drawn", lambda d, fig_dir, data_dir: TargetResult(ok=d.ok, problems=d.problems))
    return tried


def test_each_screen_takes_the_first_route_that_passes_there(tmp_path, monkeypatch):
    tried = _fake_screens(monkeypatch, failing={("sequence", "device")})
    chosen = _choose(tmp_path, _reply("draw"), _illustration())
    assert chosen.route == "draw" and chosen.device_route == "cutout" and chosen.device_status == "ready"
    assert tried == [("sequence", "web"), ("sequence", "device"), ("cutout", "device")]  # the web is not drawn again
    assert chosen.attempts[0].why == "web: passed; device: picture-text"


def test_a_device_with_nothing_readable_leaves_the_figure_web_only_never_failed(tmp_path, monkeypatch):
    _fake_screens(monkeypatch, failing={("sequence", "device"), ("cutout", "device"), ("crop", "device")})
    chosen = _choose(tmp_path, _reply("draw"), _illustration())
    assert chosen.route == "draw" and chosen.results["web"].ok
    assert chosen.device_status == "web only" and not chosen.results["device"].ok


def test_a_device_picture_over_pages_is_readable_but_not_one_page():
    assert routes.device_status(TargetResult(ok=True, pages=[{}, {}])) == "pages"
    assert routes.device_status(TargetResult(ok=True, pages=[{}])) == "ready"
    assert routes.device_status(TargetResult(ok=False)) == "web only"
    assert routes.device_status(None) == "web only"
