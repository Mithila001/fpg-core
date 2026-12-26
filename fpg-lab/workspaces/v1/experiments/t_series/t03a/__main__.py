"""Headless T03-A evaluation."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

from .evaluation import evaluate
from .geometry import initial_candidate, random_candidate
from .preparation import prepare, templates
from .settings import read_settings, system_settings
from .storage import save_evaluation
from fpg_lab.foundation.serialization import to_jsonable


def main():
    parser = argparse.ArgumentParser(description="Evaluate a T03-A candidate")
    parser.add_argument("--template", choices=tuple(templates()), default="Average")
    parser.add_argument("--hallways", type=int, default=2)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--candidate", type=Path)
    group.add_argument("--seed", type=int)
    args = parser.parse_args()
    try:
        request = templates()[args.template]
        settings, system = read_settings(), system_settings()
        spec = prepare(request, args.hallways, settings, document=system)
        if args.candidate:
            candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
        else:
            candidate = {"specification_id": spec.identity,
                         "points": random_candidate(spec, initial_candidate(spec, settings), args.seed)}
        started = perf_counter()
        result = evaluate(spec, candidate, settings=settings)
        output = {"status": "completed", "candidate": candidate, "result": result,
                  "elapsed_seconds": perf_counter() - started}
        saved = save_evaluation(
            {"request": request, "hallways": args.hallways, "settings": settings, "system": system,
             "template": args.template, "seed": args.seed},
            {"result": result, "elapsed": output["elapsed_seconds"], "size": spec.size,
             "specification": to_jsonable(spec.specification), "specification_id": spec.identity,
             "points": candidate["points"]},
        )
        print(json.dumps({**output, "run_id": saved["id"]}, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(json.dumps({"status": "invalid_input", "error": str(exc)}), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
