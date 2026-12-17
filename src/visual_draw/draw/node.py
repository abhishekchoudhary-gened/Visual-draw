"""The Node worker in ``layout/`` (ELK, Penrose, rough.js): one long-lived process, one JSON job per line in, one JSON
answer per line out. It starts on the first call and stays up, so Node and its libraries load once instead of once per
call; ``stop()`` ends it (a chapter run does, to give its memory back) and the next call starts a new one.

Its threads are capped: V8 garbage-collects and compiles on the main thread (``--single-threaded``), so the worker
uses about one core however much it is asked to do.
"""

from __future__ import annotations

import atexit
import json
import subprocess
import tempfile
import threading
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parents[3] / "layout"
TIMEOUT_S = 60
NODE_FLAGS = ("--single-threaded",)

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_stderr = None


class WorkerError(RuntimeError):
    """The worker refused the job, could not satisfy it, crashed or took too long."""


def _start() -> subprocess.Popen:
    global _proc, _stderr  # noqa: PLW0603 - one worker per Python process
    if _proc is None or _proc.poll() is not None:
        _stop_locked()
        _stderr = tempfile.TemporaryFile()
        _proc = subprocess.Popen(
            ["node", *NODE_FLAGS, "worker.mjs"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=_stderr,
            cwd=LAYOUT_DIR, text=True, encoding="utf-8", bufsize=1,
        )
    return _proc


def _stop_locked() -> str:
    """Stop the worker; the last 500 characters it wrote on stderr, for an error message."""
    global _proc, _stderr  # noqa: PLW0603
    if _proc is not None:
        if _proc.poll() is None:
            _proc.kill()
        _proc.wait()
        _proc = None
    tail = ""
    if _stderr is not None:
        _stderr.seek(0)
        tail = _stderr.read().decode("utf-8", "replace")[-500:]
        _stderr.close()
        _stderr = None
    return tail


def stop() -> None:
    """End the worker, if it runs. The next call starts a fresh one."""
    with _lock:
        _stop_locked()


atexit.register(stop)


def call(task: str, job: dict) -> dict:
    """Run one task (``paint``, ``elk`` or ``penrose``) and return its answer."""
    with _lock:
        proc = _start()
        try:
            proc.stdin.write(json.dumps({"task": task, "job": job}) + "\n")
            proc.stdin.flush()
        except OSError as exc:
            raise WorkerError(f"{task}: the worker stopped: {_stop_locked()}") from exc
        line: list[str] = []
        reader = threading.Thread(target=lambda: line.append(proc.stdout.readline()), daemon=True)
        reader.start()
        reader.join(TIMEOUT_S)
        if reader.is_alive():
            _stop_locked()
            raise WorkerError(f"{task}: no answer in {TIMEOUT_S} s")
        if not line or not line[0]:
            raise WorkerError(f"{task} crashed: {_stop_locked()}")
    try:
        out = json.loads(line[0])
    except json.JSONDecodeError as exc:
        raise WorkerError(f"{task}: unreadable answer: {line[0][:300]}") from exc
    if not out.get("ok"):
        raise WorkerError(f"{task}: {out.get('error', 'no answer')}"[:800])
    return out
