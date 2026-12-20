
"""Run T03-A PPO experiments from a frozen scenario catalogue."""

import argparse
from collections import Counter
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import tomllib

from .catalogue import build_catalogue
from .environment import EnvConfig
from .serialization import to_jsonable
from .settings import ROOT, system_settings
from .training import benchmark, freeze, read_json, train, write_json
from .workflow import deadline, optimize, report

DEFAULT = Path(__file__).with_name("default.toml")


def configuration(path):
    values = tomllib.loads(DEFAULT.read_text(encoding="utf-8"))
    if path:
        override = tomllib.loads(path.read_text(encoding="utf-8"))
        optional = {"training": {"seconds"}, "study": {"seconds"}, "confirmation": {"seconds"},
                    "solver": {"budget_seconds"}}
        for section, edits in override.items():
            if section not in values or set(edits) - (values[section].keys() | optional.get(section, set())):
                raise ValueError(f"Unknown configuration options in {section}")
            values[section].update(edits)
    EnvConfig(**values["environment"])
    for section, keys in {
        "training": ("steps", "validation_every", "torch_threads"),
        "ppo": ("n_steps", "n_envs", "batch_size", "n_epochs"),
        "validation": ("steps_per_object",),
        "confirmation": ("steps",), "study": ("target_trials",),
        "solver": ("workers", "attempts", "scenario_limit", "hallway_count", "steps_per_object"),
        "benchmark": ("evaluations", "steps"),
    }.items():
        if any(type(values[section][k]) is not int or values[section][k] < 1 for k in keys):
            raise ValueError(f"Expected positive integers in {section}")
    solver = values["solver"]
    if not 0 <= solver["refinements"] <= 5 or solver["seconds"] <= 0:
        raise ValueError("Invalid solver limit")
    for key in ("validation", "solver", "confirmation"):
        seeds = values[key]["seeds"]
        if len(seeds) != len(set(seeds)) or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds):
            raise ValueError(f"Invalid seeds in {key}")
    return values


def prepare_run(out, config, mode, development):
    settings, scenarios = build_catalogue(**config["catalogue"])
    if development:
        scenarios = [s for s in scenarios if s["split"] != "test" and s["condition"] == "moderate"
                     and "-1x1-" in s["id"]]
    freeze(out / "catalogue.json", to_jsonable(scenarios))
    freeze(out / "split-counts.json", dict(Counter(s["split"] for s in scenarios)))
    freeze(out / "evaluator-configuration.json", {"settings": settings, "system": system_settings()})
    freeze(out / "sources.json", {"copied_sha256": read_json(ROOT / "sources.json"),
                                 "packages": {p: version(p) for p in ("fpg-core", "ortools", "shapely",
                                                                       "numpy", "gymnasium", "stable-baselines3", "torch")}})
    write_json(out / "run.json", {"mode": mode, "development": development, "configuration": config})
    return settings, scenarios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("catalogue", "benchmark", "single-trial", "optimization", "evaluation"))
    parser.add_argument("--config", type=Path, help="TOML overrides for the bundled defaults")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-run", type=Path, help="Directory containing selection.json or a single trial")
    parser.add_argument("--development", action="store_true", help="Use a small development catalogue with no test cases")
    args = parser.parse_args()
    config = configuration(args.config)
    out = args.output
    settings, scenarios = prepare_run(out, config, args.mode, args.development)
    status = "completed"
    try:
        if args.mode == "catalogue":
            print(read_json(out / "split-counts.json"))
        elif args.mode == "benchmark":
            benchmark(out, settings, scenarios, config)
        elif args.mode == "single-trial":
            best = train(out / "single", settings, scenarios, config,
                         deadline=deadline(config["training"].get("seconds")))
            write_json(out / "selection.json", {"checkpoint": "single/best.zip",
                                                 "environment": config["environment"], "score": best["score"]})
        elif args.mode == "optimization":
            optimize(out, settings, scenarios, config, development=args.development)
        elif args.mode == "evaluation":
            from .solver_evaluation import evaluate_checkpoint

            if args.model_run is None or not (args.model_run / "selection.json").exists():
                parser.error("evaluation requires --model-run with a finalized selection.json")
            if read_json(args.model_run / "catalogue.json") != read_json(out / "catalogue.json"):
                raise ValueError("Evaluation catalogue differs from the model's frozen catalogue")
            if read_json(args.model_run / "evaluator-configuration.json") != read_json(out / "evaluator-configuration.json"):
                raise ValueError("Evaluator configuration differs from the model's frozen configuration")
            selected = read_json(args.model_run / "selection.json")
            selected_config = deepcopy(config)
            selected_config["environment"] = selected["environment"]
            freeze(out / "selection.json", {**selected, "model_run": str(args.model_run)})
            write_json(out / "run.json", {"mode": args.mode, "development": args.development,
                                         "configuration": selected_config})
            evaluate_checkpoint(out / "evaluation", args.model_run / selected["checkpoint"],
                                settings, scenarios, selected_config,
                                split="development" if args.development else "test",
                                deadline=deadline(config["solver"].get("budget_seconds")))
    except (TimeoutError, KeyboardInterrupt) as exc:
        status = "interrupted"
        print(str(exc) or "Interrupted. Completed artifacts were retained.", flush=True)
        raise SystemExit(130) from None
    except BaseException:
        status = "failed"
        raise
    finally:
        report(out, status)


if __name__ == "__main__":
    main()
