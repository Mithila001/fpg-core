"""Run T01A with standalone JSON files or Lab database records."""

import argparse
import json
import signal
import sys
from copy import deepcopy
from pathlib import Path
from threading import Event

from fpg_lab.core.settings import get_settings
from fpg_lab.database.session import Database
from fpg_lab.services.common import FloorPlanTemplateService, SystemConfigurationService

from .config import Settings
from .storage import create


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--profile-id", type=int)
    parser.add_argument("--template-id", type=int)
    parser.add_argument("--database-url")
    parser.add_argument(
        "--engine", choices=("map_elites", "optuna", "compare"), default="map_elites"
    )
    for name, typ, default in (
        ("evaluations", int, 1000),
        ("seconds", float, 60),
        ("batch-size", int, 16),
        ("seed", int, 42),
        ("coordinate-sigma", float, 1.5),
        ("hallway-sigma", float, 1),
        ("horizontal-bins", int, 3),
        ("vertical-bins", int, 3),
        ("elite-count", int, 5),
        ("solver-attempts", int, 0),
        ("solver-seconds", float, 60),
    ):
        parser.add_argument("--" + name, type=typ, default=default)
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--output", type=Path, help="Parent directory for run folders")
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text(encoding="utf-8-sig")) if args.request else None
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig")) if args.profile else None
        provenance = {}
        if request is None or profile is None:
            database = Database(args.database_url or get_settings().database_url)
            with database.session_factory() as session:
                if profile is None:
                    record = SystemConfigurationService(session).resolve(args.profile_id)
                    profile = deepcopy(record.configuration_data)
                    provenance.update(profile_id=record.id, profile_hash=record.config_hash)
                if request is None:
                    if args.template_id is None:
                        raise ValueError("Supply --request or --template-id")
                    template = FloorPlanTemplateService(session).get(args.template_id)
                    request = deepcopy(template.template_data)
                    provenance.update(template_id=template.id, template_name=template.name)
        request = request.get("template_data", request)
        profile = profile.get("configuration_data", profile)
        options = {
            name: getattr(args, name) for name in Settings.__dataclass_fields__ if name != "engine"
        }
        from .runner import run

        engines = ("map_elites", "optuna") if args.engine == "compare" else (args.engine,)
        outcomes = []
        cancel = Event()
        previous_handler = signal.signal(signal.SIGINT, lambda *_: cancel.set())
        for engine in engines:
            if cancel.is_set():
                break
            path = create(args.output)
            result = run(
                request,
                profile,
                Settings(engine=engine, **options),
                path=path,
                provenance=provenance,
                cancel=cancel,
            )
            print(
                json.dumps(
                    {
                        key: result.get(key)
                        for key in (
                            "run_id",
                            "status",
                            "stop_reason",
                            "evaluated",
                            "usable",
                            "coverage",
                            "best_score",
                            "elapsed",
                            "error",
                        )
                    },
                    ensure_ascii=False,
                )
            )
            print(f"Results: {path}")
            outcomes.append(result["status"])
        signal.signal(signal.SIGINT, previous_handler)
        if cancel.is_set():
            return 130
        return 1 if any(status in ("failed", "no_usable_candidate") for status in outcomes) else 0
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"T01A: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
