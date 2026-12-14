"""Calls into the backend through the bridge scripts (``bridge/``), which run production's own code in the backend's
environment: extraction and selection (``extract_figures.py``) and the model's scene specs (``write_specs.py``).
Progress is reported as it arrives; each script writes its result file into the job's ``out_dir``.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from visual_draw.settings import Settings

BRIDGE_DIR = Path(__file__).resolve().parents[2] / "bridge"
TIMEOUT_S = 1800


class ExtractError(RuntimeError):
    """A bridge script failed; the message is the end of its output."""


def _bridge(script: str, job: dict, result: str, settings: Settings, on_progress: Callable[[str, int, int], None]) -> dict:
    proc = subprocess.Popen(
        ["uv", "run", "--frozen", "python", str(BRIDGE_DIR / script)], cwd=settings.backend_dir, text=True,
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    assert proc.stdin and proc.stderr
    proc.stdin.write(json.dumps(job))
    proc.stdin.close()
    tail: list[str] = []
    for line in proc.stderr:
        if line.startswith("PROGRESS "):
            _, stage, done, total = line.split()
            on_progress(stage, int(done), int(total))
        else:
            tail = (tail + [line.rstrip()])[-30:]
    if proc.wait(timeout=TIMEOUT_S) != 0:
        raise ExtractError("\n".join(tail[-12:]) or f"{script} exited with {proc.returncode}")
    return json.loads((Path(job["out_dir"]) / result).read_text(encoding="utf-8"))


def extract(job: dict, settings: Settings, on_progress: Callable[[str, int, int], None]) -> dict:
    """Extract and select a chapter's figures (pdf, out_dir, cache_dir, book, chapter, subject, grade)."""
    full = job | {"model": settings.model, "key_model": settings.key_model,
                  "project": settings.gcp_project, "location": settings.gcp_location}
    return _bridge("extract_figures.py", full, "result.json", settings, on_progress)


def write_specs(job: dict, settings: Settings, on_progress: Callable[[str, int, int], None]) -> dict:
    """The model's answer for each figure (out_dir, cache_dir, prompt, figures)."""
    full = job | {"model": settings.spec_model, "project": settings.gcp_project, "location": settings.gcp_location}
    return _bridge("write_specs.py", full, "specs.json", settings, on_progress)
