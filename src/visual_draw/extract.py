"""Extract and select a chapter's figures through the backend bridge (``bridge/extract_figures.py``), which runs
production's own ingestion code and prompts in the backend's environment. Progress is reported as it arrives.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from visual_draw.settings import Settings

BRIDGE = Path(__file__).resolve().parents[2] / "bridge" / "extract_figures.py"
TIMEOUT_S = 1800


class ExtractError(RuntimeError):
    pass


def extract(job: dict, settings: Settings, on_progress: Callable[[str, int, int], None]) -> dict:
    """Run the bridge on ``job`` (pdf, out_dir, cache_dir, book, chapter, subject, grade); the models and project come
    from ``settings``. ``on_progress(stage, done, total)`` for every progress line."""
    full = job | {
        "model": settings.model, "key_model": settings.key_model,
        "project": settings.gcp_project, "location": settings.gcp_location,
    }
    proc = subprocess.Popen(
        ["uv", "run", "--frozen", "python", str(BRIDGE)], cwd=settings.backend_dir, text=True,
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    assert proc.stdin and proc.stderr
    proc.stdin.write(json.dumps(full))
    proc.stdin.close()
    tail: list[str] = []
    for line in proc.stderr:
        if line.startswith("PROGRESS "):
            _, stage, done, total = line.split()
            on_progress(stage, int(done), int(total))
        else:
            tail = (tail + [line.rstrip()])[-30:]
    if proc.wait(timeout=TIMEOUT_S) != 0:
        raise ExtractError("\n".join(tail[-12:]) or f"the bridge exited with {proc.returncode}")
    return json.loads((Path(job["out_dir"]) / "result.json").read_text(encoding="utf-8"))
