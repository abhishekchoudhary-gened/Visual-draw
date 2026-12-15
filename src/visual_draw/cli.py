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
    examples = sub.add_parser("examples", help="draw the example specs on both screens and save them as a run")
    examples.add_argument("--pdf-dir", type=Path, required=True, help="the folder holding the specs' textbook PDFs")
    redraw = sub.add_parser("draw", help="Stage 4 on a run that has finished selection: write specs, draw, check")
    redraw.add_argument("run_id")
    prod = sub.add_parser("production", help="Stage 6: compare a run with production's figures, from an export")
    prod.add_argument("export", type=Path, help="the export.tar.gz made by stage6/export_production.py")
    prod.add_argument("run_id")
    prod.add_argument("--source", help="production's source id (default: the export's only matching source)")
    show = sub.add_parser("showcase", help="build the showcase page: every kind of visual, from maths, science and English")
    show.add_argument("--pdf-dir", type=Path, required=True, help="the folder holding the textbook PDFs")
    sub.add_parser("schema", help="write the scene spec's JSON Schema to schema/scene-spec.v1.json")
    args = parser.parse_args()

    if args.command == "serve":
        uvicorn.run("visual_draw.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    elif args.command == "examples":
        from visual_draw.app import data_dir
        from visual_draw.examples import run_examples

        run = run_examples(args.pdf_dir, data_dir())
        for fig in run.figures:
            for screen, r in fig.results.items():
                verdict = "ok" if r.ok else "FAIL " + ", ".join(r.problems)
                print(f"{fig.id:22} {fig.kind:10} {screen:7} {r.engine:18} {verdict}")
        print(f"{run.counts.done} of {run.counts.selected} figures pass on both screens. Open the app's Visuals tab.")
    elif args.command == "draw":
        from visual_draw.app import data_dir
        from visual_draw.chapter import draw_run
        from visual_draw.runs import load_run
        from visual_draw.settings import load_settings

        draw_run(data_dir(), args.run_id, load_settings())
        run = load_run(data_dir(), args.run_id)
        print(run.error or f"{run.counts.done} of {run.counts.selected} selected figures pass on both screens")
    elif args.command == "production":
        import json

        from visual_draw.app import data_dir
        from visual_draw.production import compare_run, load_export

        export = load_export(args.export, data_dir())
        sources = [s["source_id"] for s in export.data["sources"]]
        source = args.source or (sources[0] if len(sources) == 1 else None)
        if source is None:
            raise SystemExit(f"the export holds several sources, pick one with --source: {sources}")
        print(json.dumps(compare_run(data_dir(), args.run_id, export, source), indent=2))
    elif args.command == "showcase":
        from visual_draw.app import data_dir
        from visual_draw.showcase import build_showcase

        built = build_showcase(args.pdf_dir, data_dir())
        for item in built["items"]:
            print(f"{item['kind']:10} {item['subject']:8} {item['title'][:40]:40} {'ok' if item['ok'] else 'FAIL'}  "
                  f"web {item['ms']['web']} ms, device {item['ms']['device']} ms  ({item['why'][:60]})")
    elif args.command == "schema":
        import json

        from visual_draw.draw.spec import SceneSpec

        out = Path(__file__).resolve().parents[2] / "schema" / "scene-spec.v1.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(SceneSpec.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
