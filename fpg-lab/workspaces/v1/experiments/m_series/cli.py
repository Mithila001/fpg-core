"""Shared CLI for the retained flagship workspaces."""

import argparse
import json
from importlib import import_module

from fpg_lab.foundation.run_storage import metadata, run_path


def main(package, experiment, port):
    parser = argparse.ArgumentParser(description=f"{experiment} workspace")
    parser.add_argument("--port", type=int, default=port)
    parser.add_argument("--preset", help="Generate from a named preset without launching the UI")
    parser.add_argument("--profile", default="research-default")
    args = parser.parse_args()
    module = import_module(package)
    if args.preset is not None:
        flow = import_module(f"{package}.flow")
        runtime = import_module(f"{package}.runtime").Runtime()
        try:
            presets = runtime.store.presets()
            if args.preset not in presets:
                parser.error(f"Unknown preset {args.preset!r}")
            snapshot = flow.prepare(runtime, presets[args.preset], configuration_id=args.profile)
            run_id = runtime.store.create_run(snapshot)
            flow.execute(runtime, run_id)
            summary = metadata(run_path(runtime.store.runs, run_id))
            print(json.dumps(summary, indent=2))
            return int(summary["status"] != "completed")
        finally:
            runtime.close()

    from nicegui import ui

    module.register_pages(standalone=True)

    @ui.page("/")
    def home():
        ui.navigate.to(f"/experiments/{package.rsplit('.', 1)[-1]}")

    ui.run(host="127.0.0.1", port=args.port, reload=False, show=False,
           title=f"FPG Lab ? {experiment}", dark=True, fastapi_docs=False)
    return 0
