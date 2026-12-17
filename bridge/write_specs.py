"""Bridge into the GenEd backend: the model writes each selected figure's scene spec, or chooses the textbook crop.

Runs inside the backend's environment (``uv run --project <backend> python bridge/write_specs.py``) so the call goes
through the backend's own model client (``gened_llm.structured``: schema-checked, with its repair loop). Visual-draw's
``spec`` module, plain pydantic, is imported from its source folder. Reads one JSON job on stdin and writes
``specs.json`` into ``out_dir``; progress goes to stderr as ``PROGRESS spec <done> <total>`` lines.

The figure travels as a JSON string (Gemini's structured output refuses the spec's nested unions); it is parsed
against the full schema, and a reply that does not fit goes back to the model with the errors. Replies are cached in
the backend's ``Store`` by figure, prompt and model: running the same figures again costs nothing.

Every request starts the same way: the prompt, then the schema (several thousand tokens), then the figure's own text
and images. Gemini's implicit cache serves a repeated opening at a fraction of the price, so after the first figure
of a run most of each request's input is cached; ``usage.cached_tokens`` in ``specs.json`` shows how much.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from visual_draw.draw.spec import SceneSpec, SpecReplyParsed, SpecReplyWire  # noqa: E402

from gened_ingestion.store import Store, sha256_json  # noqa: E402
from gened_llm import (  # noqa: E402
    DataClass,
    Destination,
    GeminiClient,
    Image,
    ModelKind,
    Usage,
    model_spec,
    structured,
)

REQUEST_TIMEOUT_S = 180
PARALLEL = 4
_LOCK = threading.Lock()


USAGE_COUNTS = ("calls", "input_tokens", "output_tokens", "thinking_tokens", "cached_tokens", "repairs", "retries")


def _add(total: Usage, part: Usage) -> None:
    """Fold one figure's usage into the run's, under a lock: the figures run on a thread pool."""
    with _LOCK:
        for name in USAGE_COUNTS:
            setattr(total, name, getattr(total, name) + getattr(part, name))
        for prompt, n in part.by_prompt.items():
            total.by_prompt[prompt] = total.by_prompt.get(prompt, 0) + n
        total.served_models |= part.served_models


def _timing(usage: Usage, started: float) -> dict:
    """One figure's model work: wall-clock seconds (repairs and retries included), calls and tokens."""
    return {"cached": False, "seconds": round(time.perf_counter() - started, 2)} | {
        name: getattr(usage, name) for name in USAGE_COUNTS
    }


def main() -> None:
    job = json.loads(sys.stdin.read())
    out_dir = Path(job["out_dir"])
    prompt_path = Path(job["prompt"])
    prompt_text = prompt_path.read_text(encoding="utf-8")
    prompt_name = prompt_path.stem
    prompt_sha = hashlib.sha256(prompt_text.encode()).hexdigest()
    schema = json.dumps({"type": "gened.scene_spec_schema", "$defs": SceneSpec.model_json_schema()["$defs"]})
    store = Store(Path(job["cache_dir"]))
    client = GeminiClient(model_spec(job["model"], ModelKind.GENERATION), job["project"], REQUEST_TIMEOUT_S, job["location"])
    usage = Usage()
    figures = job["figures"]
    done = 0

    def one(fig: dict) -> dict:
        images = [Path(p).read_bytes() for p in fig["crops"]]
        context = {
            "type": "gened.figure", "role": fig["role"], "printed_text": fig["printed_text"],
            "description": fig["description"], "neighbouring_text": fig["neighbouring_text"],
        }
        basis = [[hashlib.sha256(b).hexdigest() for b in images], context]
        key = sha256_json([basis, prompt_sha, client.model_id])
        cached = store.cached("scene_spec", key, basis)
        mine = Usage()
        started = time.perf_counter()
        if cached is None:
            try:
                result = structured(
                    client, mine, prompt_name=prompt_name, instructions=prompt_text,
                    parts=[schema, json.dumps(context, ensure_ascii=False), *(Image(b) for b in images)],
                    output=SpecReplyParsed, schema_model=SpecReplyWire,
                    data_class=DataClass.CONTENT, destination=Destination.GLOBAL_MODEL_ENDPOINT,
                )
            except Exception as exc:  # noqa: BLE001 - one figure's failure is reported, the others go on
                _add(usage, mine)
                return {"id": fig["id"], "error": f"{type(exc).__name__}: {exc}"[:600], "model": _timing(mine, started)}
            cached = result.value.reply().model_dump(mode="json")
            store.remember_generation("scene_spec", key, cached, result.raw, result.model_version, basis)
            _add(usage, mine)
            return {"id": fig["id"], "reply": cached, "model": _timing(mine, started)}
        return {"id": fig["id"], "reply": cached, "model": {"cached": True, "seconds": 0.0, "calls": 0}}

    results = []
    print(f"PROGRESS spec 0 {len(figures)}", file=sys.stderr, flush=True)

    def finished(answer: dict) -> None:
        nonlocal done
        results.append(answer)
        done += 1
        print(f"PROGRESS spec {done} {len(figures)}", file=sys.stderr, flush=True)

    # The first figure goes alone, so its request has put the shared opening in Gemini's cache before the rest arrive.
    for answer in map(one, figures[:1]):
        finished(answer)
    with ThreadPoolExecutor(PARALLEL) as pool:
        for answer in pool.map(one, figures[1:]):
            finished(answer)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "specs.json").write_text(json.dumps({
        "model": client.model_id, "prompt": prompt_name, "usage": usage.as_record(), "figures": results,
    }), encoding="utf-8")


if __name__ == "__main__":
    main()
