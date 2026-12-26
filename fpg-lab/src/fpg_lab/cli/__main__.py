"""Launch Lab, run an experiment, or inspect saved runs."""

import argparse
import json
import os
import subprocess

from fpg_lab.foundation.configuration import lab_settings
from fpg_lab.foundation.json_storage import read_json
from fpg_lab.foundation.run_storage import list_runs, metadata, observation_path, run_path, run_root
from fpg_lab.foundation.settings import DATA_DIR, SOURCE_ROOT
from fpg_lab.workspace_manager.discovery import discover, find_experiment
from fpg_lab.workspace_manager.lifecycle import WorkspaceManager, worker_command
from fpg_lab.workspace_manager.migration import legacy_runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list", help="List workspaces and experiments")
    run = commands.add_parser("run", help="Run an experiment in its workspace")
    run.add_argument("experiment", help="Experiment id or workspace/experiment")
    run.add_argument("arguments", nargs=argparse.REMAINDER)
    developer = commands.add_parser("workspace", help="Run workspace checks or a local Python module")
    developer.add_argument("workspace")
    developer.add_argument("module", help="core-path, test, or a Python module")
    developer.add_argument("arguments", nargs=argparse.REMAINDER)
    history = commands.add_parser("runs", help="List metadata for saved runs")
    history.add_argument("experiment")
    show = commands.add_parser("show", help="Read a run or one observation")
    show.add_argument("experiment")
    show.add_argument("run_id")
    display = show.add_mutually_exclusive_group()
    display.add_argument("--detail", action="store_true")
    display.add_argument("--observation", type=int)
    args = parser.parse_args()

    try:
        workspaces = tuple(discover())
        if args.command is None:
            launch_ui(workspaces)
            return
        if args.command == "list":
            print(json.dumps({f"{workspace.id}/{experiment.id}": experiment.series
                              for workspace in workspaces for experiment in workspace.experiments},
                             indent=2))
            return
        if args.command == "workspace":
            workspace = next((item for item in workspaces if item.id == args.workspace), None)
            if workspace is None:
                raise ValueError(f"Unknown workspace {args.workspace!r}")
            raise SystemExit(subprocess.call(
                worker_command(workspace, args.module, *args.arguments), cwd=SOURCE_ROOT,
            ))
        workspace, experiment = find_experiment(workspaces, args.experiment)
        if args.command == "run":
            raise SystemExit(subprocess.call(
                worker_command(workspace, "run", experiment.module, *args.arguments),
            ))

        root = run_root(experiment.series, experiment.id, workspace=workspace.id)
        if workspace.legacy_layout:
            legacy_runs(experiment.series, experiment.id, root)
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
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False))


def launch_ui(workspaces):
    settings = lab_settings().get("ui", {})
    host = os.getenv("FPG_LAB_HOST", settings.get("host", "127.0.0.1"))
    port = int(os.getenv("FPG_LAB_PORT", settings.get("port", 8080)))
    if not 1 <= port <= 65535:
        raise ValueError("Lab UI port must be between 1 and 65535")
    browser_host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    if ":" in browser_host:
        browser_host = f"[{browser_host}]"
    manager = WorkspaceManager(f"http://{browser_host}:{port}/")
    os.environ["NICEGUI_STORAGE_PATH"] = str(DATA_DIR / ".nicegui")

    from nicegui import app, ui

    from fpg_lab.ui.pages import register_pages

    app.on_shutdown(manager.close)
    register_pages(workspaces, manager)
    ui.run(host=host, port=port, show=False, reload=False, title="FPG Lab",
           dark=True, fastapi_docs=False)


if __name__ == "__main__":
    main()
