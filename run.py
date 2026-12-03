import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))


def serve(port, bind):
    if not (ROOT / "docs/index.html").is_file():
        raise SystemExit("Dashboard files missing. Extract the docs folder beside run.py.")
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / "docs"))
    with ThreadingHTTPServer((bind, port), handler) as server:
        print(
            f"Open http://{bind}:{server.server_port}/ in a browser. Press Ctrl+C to stop.",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="Reproduce When Does a Chase Turn?")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser(
        "serve", help="Open the prebuilt offline app using Python's standard library"
    )
    start.add_argument("--port", type=int, default=8000)
    start.add_argument("--bind", default="127.0.0.1")
    for stage in ("build", "prepare", "train", "export", "phase", "verify"):
        sub = commands.add_parser(stage)
        if stage != "verify":
            sub.add_argument("--format", choices=["both", "t20", "oneday"], default="both")
        if stage in ("build", "prepare"):
            sub.add_argument(
                "--archive", type=Path, default=ROOT / "data/raw/all_json.zip"
            )
            sub.add_argument(
                "--cutoff",
                default=None,
                help="Last match date, inclusive (YYYY-MM-DD); defaults to the frozen project cutoff",
            )
        if stage in ("build", "train"):
            sub.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
            sub.add_argument("--threads", type=int, default=2, choices=range(1, 17))
            sub.add_argument("--tune-stride", type=int, default=6)
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.port, args.bind)
        return
    if not (ROOT / "src/chase/settings.py").is_file():
        parser.error("Source package missing. Extract the complete project ZIP so src/chase is beside run.py.")
    from chase.settings import CUTOFF, FORMATS

    if args.command == "verify":
        from chase.verify import verify

        verify()
        return
    formats = (
        list(FORMATS.values()) if args.format == "both" else [FORMATS[args.format]]
    )
    if args.command == "phase":
        from chase.phase_comparison import write_phase_comparison

        for fmt in formats:
            write_phase_comparison(fmt)
    if args.command in ("build", "prepare"):
        from datetime import date
        from chase.parse import archive_catalog, build_format

        args.cutoff = args.cutoff or CUTOFF
        date.fromisoformat(args.cutoff)
        if not args.archive.is_file():
            parser.error(
                f"Archive missing: {args.archive}. See README.md for the frozen input."
            )
        archive_catalog(args.archive, args.cutoff)
        for fmt in formats:
            build_format(args.archive, fmt)
    if args.command in ("build", "train"):
        if args.tune_stride < 1:
            parser.error("--tune-stride must be positive")
        from chase.model import evaluate, train_one

        with ProcessPoolExecutor(args.jobs) as pool:
            jobs = [
                pool.submit(train_one, fmt, model, args.tune_stride, args.threads)
                for fmt in formats
                for model in ("m1", "m2", "m3")
            ]
            for job in jobs:
                job.result()
        for fmt in formats:
            evaluate(fmt)
    if args.command in ("build", "export"):
        from chase.export import export_format, summary

        for fmt in formats:
            export_format(fmt)
        summary()
    if args.command == "build" and args.format == "both":
        from chase.verify import verify
        from scripts.diagnostics import main as diagnostics

        verify()
        diagnostics()
    print("Finished.", flush=True)


if __name__ == "__main__":
    main()
