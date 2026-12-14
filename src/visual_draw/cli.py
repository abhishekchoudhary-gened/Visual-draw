"""``vd``: the one command that runs the experiment."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(prog="vd", description="Visual-draw experiment")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="start the web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--reload", action="store_true", help="restart on code changes")
    spike = sub.add_parser("spike", help="Stage 1: draw the hand-written specs and save them as the 'spike' run")
    spike.add_argument("--pdf", type=Path, required=True, help="the chapter PDF the specs' figures come from")
    args = parser.parse_args()

    if args.command == "serve":
        uvicorn.run("visual_draw.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    elif args.command == "spike":
        from visual_draw.app import data_dir
        from visual_draw.spike import run_spike

        run = run_spike(args.pdf, data_dir())
        for fig in run.figures:
            for engine, by in fig.results.items():
                for screen, r in by.items():
                    print(f"{fig.id:22} {engine:8} {screen:7} {'ok' if r.ok else 'FAIL ' + ', '.join(r.problems)}")
        print(f"{run.counts.done} of {run.counts.selected} figures pass everywhere. Open the app's Visuals tab.")


if __name__ == "__main__":
    main()
