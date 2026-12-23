"""Headless T03-A evaluation."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

from .evaluation import evaluate
from .geometry import initial_candidate, random_candidate
from .preparation import prepare, templates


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
        spec = prepare(request, args.hallways)
        if args.candidate:
            candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
        else:
            candidate = {"specification_id": spec.identity,
                         "points": random_candidate(spec, initial_candidate(spec), args.seed)}
        started = perf_counter()
        result = evaluate(spec, candidate)
        output = {"status": "completed", "candidate": candidate, "result": result,
                  "elapsed_seconds": perf_counter() - started}
        print(json.dumps(output, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(json.dumps({"status": "invalid_input", "error": str(exc)}), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
