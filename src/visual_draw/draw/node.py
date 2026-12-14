"""Calls to the Node workers in ``layout/`` (Penrose, ELK, rough.js): one JSON job in on stdin, one JSON answer out."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parents[3] / "layout"
TIMEOUT_S = 60


class WorkerError(RuntimeError):
    """A worker refused the job, could not satisfy it, or crashed."""


def call(script: str, job: dict) -> dict:
    done = subprocess.run(
        ["node", script], input=json.dumps(job), capture_output=True, text=True, cwd=LAYOUT_DIR, timeout=TIMEOUT_S,
        check=False,
    )
    try:
        out = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise WorkerError(f"{script} crashed: {done.stderr[-500:]}") from exc
    if not out.get("ok"):
        raise WorkerError(f"{script}: {out.get('error', 'no answer')}"[:800])
    return out
