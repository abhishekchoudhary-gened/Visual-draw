from fastapi.testclient import TestClient

from visual_draw.app import create_app
from visual_draw.stages import STAGES


def _client(tmp_path):
    return TestClient(create_app(tmp_path))


def test_the_api_answers_with_no_runs(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/runs").json() == []
    assert [s["id"] for s in client.get("/api/stages").json()] == [s.id for s in STAGES]
    assert client.get("/api/theme").json()["targets"]["device"]["width"] == 320


def test_runs_are_listed_newest_first_and_a_broken_one_is_skipped(tmp_path):
    for run_id, created in (("a", "2026-12-01T10:00:00Z"), ("b", "2026-12-02T10:00:00Z")):
        (tmp_path / "runs" / run_id).mkdir(parents=True)
        (tmp_path / "runs" / run_id / "run.json").write_text(
            f'{{"id": "{run_id}", "chapter": "Synthetic chapter", "created_at": "{created}", "stage": "extract"}}'
        )
    (tmp_path / "runs" / "broken").mkdir()
    (tmp_path / "runs" / "broken" / "run.json").write_text("{not json")
    assert [r["id"] for r in _client(tmp_path).get("/api/runs").json()] == ["b", "a"]


def test_the_page_is_served(tmp_path):
    page = _client(tmp_path).get("/")
    assert page.status_code == 200 and "Visual-draw" in page.text and "js/main.js" in page.text
    assert page.headers["cache-control"] == "no-cache"  # nobody is left on an old copy of the UI


def test_only_extraction_selection_and_the_spec_call_a_model():
    assert {s.id for s in STAGES if s.by == "model"} == {"extract", "select", "spec"}


def test_the_showcase_is_served_once_built_and_explained_when_not(tmp_path):
    client = _client(tmp_path)
    missing = client.get("/api/showcase")
    assert missing.status_code == 404 and "vd showcase" in missing.json()["detail"]
    (tmp_path / "showcase").mkdir()
    (tmp_path / "showcase" / "showcase.json").write_text('{"kinds": [], "items": []}')
    assert client.get("/api/showcase").json() == {"kinds": [], "items": []}


def test_the_showcase_explains_every_kind_and_route():
    from visual_draw.showcase import KINDS

    assert {k["kind"] for k in KINDS} == {"sequence", "panels", "structure", "diagram", "cutout", "crop"}
    assert {k["route"] for k in KINDS} == {"draw", "cutout", "crop"}
    assert all(k["how"] and k["when"] and k["cost"] for k in KINDS)
