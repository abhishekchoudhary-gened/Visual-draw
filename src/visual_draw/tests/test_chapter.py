from fastapi.testclient import TestClient

from visual_draw import chapter
from visual_draw.app import create_app
from visual_draw.runs import load_run
from visual_draw.settings import load_settings

FORM = {
    "book_title": "Synthetic Book", "subject": "mathematics", "grade": "6", "chapter_number": "1",
    "chapter_title": "Synthetic chapter",
}
PDF = b"%PDF-1.4 synthetic test file"


def _client(tmp_path):
    return TestClient(create_app(tmp_path, start_runs=False))


def test_an_upload_creates_a_run_and_keeps_the_pdf(tmp_path):
    res = _client(tmp_path).post("/api/runs", data=FORM, files={"pdf": ("ch1.pdf", PDF, "application/pdf")})
    assert res.status_code == 202
    run = load_run(tmp_path, res.json()["id"])
    assert run.stage == "upload" and not run.finished
    assert run.source["chapter_number"] == 1 and run.source["pdf_file"] == "ch1.pdf"
    assert (tmp_path / "runs" / run.id / "source.pdf").read_bytes() == PDF


def test_an_upload_that_is_not_a_pdf_or_is_incomplete_is_refused(tmp_path):
    client = _client(tmp_path)
    assert client.post("/api/runs", data=FORM, files={"pdf": ("x.pdf", b"hello", "application/pdf")}).status_code == 422
    partial = {k: v for k, v in FORM.items() if k != "chapter_title"}
    assert client.post("/api/runs", data=partial, files={"pdf": ("x.pdf", PDF, "application/pdf")}).status_code == 422
    assert client.get("/api/runs").json() == []


def _group(gid: str, role: str | None) -> dict:
    return {"id": gid, "section": gid.split(":")[0], "section_title": "Synthetic", "role": role, "reason": "synthetic",
            "alt_text": ["synthetic"], "neighbouring_text": "", "crops": [{"file": f"{gid}.png", "pdf_page": 2}]}


def test_a_run_selects_every_role_but_decorative_and_records_the_models(tmp_path, monkeypatch):
    upload = chapter.ChapterUpload(**{k: v for k, v in FORM.items()})
    run = chapter.create_run(tmp_path, upload, PDF, "ch1.pdf")
    seen = []

    def fake_extract(job, settings, on_progress):
        seen.append(job)
        on_progress("read_pages", 1, 2)
        return {
            "model": "synthetic-model", "fallback_model": None, "prompts": {"figure_role": "figure_role_v2"},
            "pages": 2, "unreadable_pages": [2], "usage": {"calls": 3},
            "groups": [_group("1.1:g0", "teaching"), _group("1.1:g1", "decorative"), _group("1.2:g0", "exercise"),
                       _group("1.3:g0", "reference")],
        }

    monkeypatch.setattr(chapter, "extract", fake_extract)
    chapter.run_chapter(tmp_path, run.id, load_settings(), draw=False)
    done = load_run(tmp_path, run.id)
    assert done.finished and done.stage == "select" and done.error is None
    assert (done.counts.found, done.counts.selected) == (4, 3)
    assert [f.selected for f in done.figures] == [True, False, True, True]
    assert done.models["model"] == "synthetic-model" and done.notes == ["PDF pages no model could read: [2]"]
    assert seen[0]["chapter"]["ordinal"] == 1 and seen[0]["book"]["title"] == "Synthetic Book"


def test_a_failed_extraction_stops_the_run_with_its_reason(tmp_path, monkeypatch):
    run = chapter.create_run(tmp_path, chapter.ChapterUpload(**FORM), PDF, "ch1.pdf")

    def broken(job, settings, on_progress):
        raise chapter.ExtractError("Section 1.2 starts again on PDF page 14")

    monkeypatch.setattr(chapter, "extract", broken)
    chapter.run_chapter(tmp_path, run.id, load_settings())
    done = load_run(tmp_path, run.id)
    assert done.finished and "starts again" in done.error and done.stage == "extract"


def test_drawing_needs_a_run_that_has_finished_selection(tmp_path):
    client = _client(tmp_path)
    run = client.post("/api/runs", data=FORM, files={"pdf": ("ch1.pdf", PDF, "application/pdf")}).json()
    assert client.post(f"/api/runs/{run['id']}/draw").status_code == 409
    assert client.post("/api/runs/nope/draw").status_code == 404
