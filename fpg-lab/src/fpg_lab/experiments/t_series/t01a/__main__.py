"""Run T01A with standalone JSON files or saved Lab catalogue records."""

import argparse
import json
import signal
import sys
from copy import deepcopy
from pathlib import Path
from threading import Event

from fpg_lab.foundation.catalog import trial_catalog

from .config import Settings
from .storage import create
from .trial_profile import PROFILE_PATH, read_profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--profile", type=Path, help="Explicit comparison profile TOML or JSON")
    profiles.add_argument("--profile-id", type=int, help="Explicit comparison profile from the Lab catalogue")
    parser.add_argument("--template-id", type=int)
    for name, typ, default in (
        ("evaluations", int, 1000),
        ("seconds", float, 60),
        ("batch-size", int, 16),
        ("seed", int, 42),
        ("coordinate-sigma", float, 1.5),
        ("hallway-sigma", float, 1),
        ("horizontal-bins", int, 3),
        ("vertical-bins", int, 3),
        ("garage-bins", int, 3),
        ("veranda-bins", int, 3),
        ("room-spread-bins", int, 3),
        ("hallway-spread-bins", int, 3),
    ):
        parser.add_argument("--" + name, type=typ, default=default)
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--output", type=Path, help="Parent directory for run folders")
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8-sig")) if args.request else None
        profile_path = args.profile or (PROFILE_PATH if args.profile_id is None else None)
        profile = read_profile(profile_path) if profile_path is not None else None
        provenance = {"profile_file": str(profile_path)} if profile_path is not None else {}
        if request is None or profile is None:
            catalog = trial_catalog()
            if profile is None:
                record = next((row for row in catalog["profiles"] if row["id"] == args.profile_id), None)
                if record is None:
                    raise ValueError("Unknown comparison profile ID. See config/local/trial-catalog.toml.")
                profile = deepcopy(record["configuration_data"])
                provenance.update(profile_id=record["id"], profile_hash=record["config_hash"])
            if request is None:
                if args.template_id is None:
                    raise ValueError("Supply --request or --template-id")
                template = next((row for row in catalog["templates"] if row["id"] == args.template_id), None)
                if template is None:
                    raise ValueError("Unknown floor-plan template ID.")
                request = deepcopy(template["template_data"])
                provenance.update(template_id=template["id"], template_name=template["name"])
        request = request.get("template_data", request)
        profile = profile.get("configuration_data", profile)
        options = {name: getattr(args, name) for name in Settings.__dataclass_fields__}
        from .runner import run

        cancel = Event()
        previous_handler = signal.signal(signal.SIGINT, lambda *_: cancel.set())
        try:
            path = create(args.output)
            result = run(
                request, profile, Settings(**options), path=path,
                provenance=provenance, cancel=cancel,
            )
        finally:
            signal.signal(signal.SIGINT, previous_handler)
        print(json.dumps(
            {key: result.get(key) for key in (
                "run_id", "status", "stop_reason", "evaluated", "usable", "coverage",
                "best_score", "elapsed", "lifecycle", "error",
            )}, ensure_ascii=False,
        ))
        print(f"Results: {path}")
        if cancel.is_set():
            return 130
        return 1 if result["status"] in ("failed", "no_usable_candidate") else 0
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"T01A: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
