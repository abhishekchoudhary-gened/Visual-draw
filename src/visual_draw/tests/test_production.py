"""The production comparison on a synthetic export (no production data, no server)."""

import io
import json
import tarfile

from visual_draw import chapter
from visual_draw.production import _iou, compare_run, load_export
from visual_draw.runs import FigureResult, load_run, run_dir, save_run

SHA = {name: name[0] * 64 for name in ("aa", "bb", "cc", "dd", "ee", "ff")}


def _run(tmp_path):
    upload = chapter.ChapterUpload(book_title="Synthetic Book", subject="mathematics", grade=6, chapter_number=1,
                                   chapter_title="Synthetic", first_page=3)
    run = chapter.create_run(tmp_path, upload, b"%PDF-1.4 synthetic", "ch.pdf")
    groups = [
        {"id": "1.1:g0", "crops": [{"pdf_page": 4, "box": [100, 100, 400, 600]}]},  # matches production's 1.1:3
        {"id": "1.2:g0", "crops": [{"pdf_page": 6, "box": [500, 100, 700, 900]}]},  # production has nothing here
    ]
    (run_dir(tmp_path, run.id) / "extract").mkdir()
    (run_dir(tmp_path, run.id) / "extract" / "result.json").write_text(json.dumps({"groups": groups}))
    figures = [FigureResult(id=g["id"], title=g["id"], source="", stage="checks", ok=True, selected=True) for g in groups]
    save_run(tmp_path, run.model_copy(update={"figures": figures, "stage": "checks", "finished": True}))
    return run.id


def _export(tmp_path):
    data = {
        "sources": [{"source_id": "synthetic-6-ch1", "first_pdf_page": 1, "pdf_sha256": "0" * 64}],
        # production's PDF starts the chapter on page 1, ours on page 3: page 2 there is page 4 here
        "crop_sources": [{"source_id": "synthetic-6-ch1", "crop_sha256": SHA["aa"], "page": 2, "box": [110, 90, 410, 610]}],
        "targets": [
            {"source_id": "synthetic-6-ch1", "target_key": "1.1:3", "state": "drawn", "concept": {"crops": [{"sha256": SHA["aa"]}]}},
            {"source_id": "synthetic-6-ch1", "target_key": "1.4:1", "state": "drawn", "concept": {"crops": []}},
        ],
        "candidates": [
            {"source_id": "synthetic-6-ch1", "target_key": "1.1:3", "origin": "drawn", "state": "reviewed", "decision": "accept",
             "image_sha256": SHA["bb"], "code_sha256": SHA["cc"], "created_at": "2026-12-01", "model": "synthetic",
             "title": "t", "reason_codes": ["accepted_as_is"]},
            {"source_id": "synthetic-6-ch1", "target_key": "1.1:3", "origin": "drawn", "state": "reviewed", "decision": "reject",
             "image_sha256": SHA["dd"], "code_sha256": SHA["ee"], "created_at": "2026-12-05", "model": "synthetic",
             "title": "t", "reason_codes": ["cluttered"]},
        ],
        "device_images": [
            {"source_sha256": SHA["cc"], "state": "refused", "problems": ["render:text-overlap"], "profile": "device-2",
             "image_sha256": None, "created_at": "2026-12-02"},
        ],
        "errors": [],
    }
    path = tmp_path / "export.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for name, payload in (("export.json", json.dumps(data).encode()), (f"objects/{SHA['bb']}", b"\x89PNG synthetic")):
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return path


def test_boxes_overlap_as_intersection_over_union():
    assert _iou([0, 0, 100, 100], [0, 0, 100, 100]) == 1
    assert _iou([0, 0, 100, 100], [200, 200, 300, 300]) == 0
    assert round(_iou([0, 0, 100, 100], [0, 50, 100, 150]), 3) == 0.333


def test_a_run_is_matched_to_production_by_page_and_box(tmp_path):
    run_id = _run(tmp_path)
    report = compare_run(tmp_path, run_id, load_export(_export(tmp_path), tmp_path), "synthetic-6-ch1")
    figures = {f.id: f for f in load_run(tmp_path, run_id).figures}

    matched = figures["1.1:g0"]
    assert matched.production_info["target_key"] == "1.1:3"
    assert matched.production_info["decision"] == "accept"  # the accepted picture, though a later one was rejected
    assert matched.production_info["device"] == {"state": "refused", "problems": ["render:text-overlap"], "profile": "device-2"}
    assert (tmp_path / matched.production).read_bytes() == b"\x89PNG synthetic"
    assert figures["1.2:g0"].production is None

    assert report["matched"] == 1 and report["only_ours"] == ["1.2:g0"] and report["only_production"] == ["1.4:1"]
    assert report["same_pdf"] is False and report["production_device_ready"] == 0
