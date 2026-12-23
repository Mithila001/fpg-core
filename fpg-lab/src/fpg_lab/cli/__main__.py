"""Launch Lab or inspect experiment runs from a headless shell."""

import argparse
import json
import os

from fpg_lab.foundation.configuration import lab_settings
from fpg_lab.foundation.discovery import discover
from fpg_lab.foundation.json_storage import read_json
from fpg_lab.foundation.run_storage import list_runs, metadata, observation_path, run_path, run_root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list", help="List active experiment packages")
    history = commands.add_parser("runs", help="List metadata for saved runs")
    history.add_argument("experiment")
    show = commands.add_parser("show", help="Read a run or one observation")
    show.add_argument("experiment")
    show.add_argument("run_id")
    display = show.add_mutually_exclusive_group()
    display.add_argument("--detail", action="store_true")
    display.add_argument("--observation", type=int)
    args = parser.parse_args()

    if args.command is None:
        launch_ui()
        return
    locations = {code: series for series, code, _ in discover()}
    if args.command == "list":
        print(json.dumps(locations, indent=2))
        return
    if args.experiment not in locations:
        parser.error(f"Unknown experiment {args.experiment!r}")
    root = run_root(locations[args.experiment], args.experiment)
    try:
        if args.command == "runs":
            value = [{**summary, "run_id": path.name} for path, summary in list_runs(root)]
        else:
            path = run_path(root, args.run_id)
            value = metadata(path)
            if args.detail:
                value = {"metadata": value, "configuration": read_json(path / "configuration.json"),
                         "results": read_json(path / "results.zlib")}
            elif args.observation is not None:
                value = read_json(observation_path(path, args.observation))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False))


def launch_ui():
    settings = lab_settings().get("ui", {})
    host = os.getenv("FPG_LAB_HOST", settings.get("host", "127.0.0.1"))
    port = int(os.getenv("FPG_LAB_PORT", settings.get("port", 8080)))
    if not 1 <= port <= 65535:
        raise ValueError("Lab UI port must be between 1 and 65535")

    from nicegui import ui

    from fpg_lab.ui.pages import register_pages

    register_pages()
    ui.run(host=host, port=port, show=False, reload=False, title="FPG Lab",
           dark=True, fastapi_docs=False)


if __name__ == "__main__":
    main()
