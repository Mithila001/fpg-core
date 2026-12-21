
"""Run T03-A PPO experiments from a frozen scenario catalogue."""

import argparse
from collections import Counter
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import tomllib

from .catalogue import build_catalogue, scenario_panel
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
        optional = {"training": {"seconds", "tensorboard_detailed"}, "study": {"seconds"},
                    "confirmation": {"seconds"}, "solver": {"budget_seconds", "diverse_panel", "exclude_scenarios"}}
        for section, edits in override.items():
            if section not in values or set(edits) - (values[section].keys() | optional.get(section, set())):
                raise ValueError(f"Unknown configuration options in {section}")
            values[section].update(edits)
    EnvConfig(**values["environment"])
    for section, keys in {
        "training": ("steps", "validation_every", "torch_threads"),
        "ppo": ("n_steps", "n_envs", "batch_size", "n_epochs"),
        "validation": ("steps_per_object",),
        "comparison": ("steps_per_object", "hallway_count"),
        "confirmation": ("steps",), "study": ("target_trials",),
        "solver": ("workers", "attempts", "scenario_limit", "hallway_count", "steps_per_object"),
        "benchmark": ("evaluations", "steps"),
    }.items():
        if any(type(values[section][k]) is not int or values[section][k] < 1 for k in keys):
            raise ValueError(f"Expected positive integers in {section}")
    solver = values["solver"]
    if not 0 <= solver["refinements"] <= 5 or solver["seconds"] <= 0:
        raise ValueError("Invalid solver limit")
    limit = values["validation"]["scenario_limit"]
    if type(limit) is not int or limit < 0:
        raise ValueError("Validation scenario_limit must be a nonnegative integer")
    for key in ("validation", "solver", "confirmation", "comparison"):
        seeds = values[key]["seeds"]
        if len(seeds) != len(set(seeds)) or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds):
            raise ValueError(f"Invalid seeds in {key}")
    for key in ("validation", "comparison"):
        guided = values[key]["guided"]
        if (not values[key]["seeds"] or not guided or any(type(item) is not bool for item in guided)
                or len(set(guided)) != len(guided)):
            raise ValueError(f"Expected seeds and distinct initialization methods in {key}")
    for value in (values["training"].get("tensorboard_detailed", False), solver.get("diverse_panel", False)):
        if type(value) is not bool:
            raise ValueError("tensorboard_detailed and diverse_panel must be boolean")
    excluded = solver.get("exclude_scenarios", [])
    if not isinstance(excluded, list) or any(not isinstance(item, str) for item in excluded):
        raise ValueError("exclude_scenarios must be a list of scenario IDs")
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
    context = {"mode": mode, "development": development, "configuration": config}
    if mode == "v2":
        freeze(out / "run.json", context)
    else:
        write_json(out / "run.json", context)
    return settings, scenarios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("catalogue", "benchmark", "single-trial", "optimization", "evaluation", "v2"))
    parser.add_argument("--config", type=Path, help="TOML overrides for the bundled defaults")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-run", type=Path, help="Directory containing selection.json or a single trial")
    parser.add_argument("--trial21-checkpoint", type=Path, help="Optional historical PPO ZIP for the V2 comparison")
    parser.add_argument("--development", action="store_true", help="Use a small development catalogue with no test cases")
    args = parser.parse_args()
    if args.mode == "v2" and args.config is None:
        parser.error("v2 requires --config configs/t03a-v2.toml or a V2 TOML override")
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
        elif args.mode == "v2":
            from .refinement import compare

            panel = scenario_panel(scenarios, "validation", config["validation"]["scenario_limit"])
            freeze(out / "validation-panel.json", [
                {"id": s["id"], "family": s["family"], "condition": s["condition"],
                 "aspect_ratio": s["request"]["aspect_ratio"]} for s in panel
            ])
            best = train(out / "single", settings, scenarios, config,
                         deadline=deadline(config["training"].get("seconds")),
                         focused_logs=out / "tensorboard" / "v2", panel_scenarios=panel)
            selected = {"checkpoint": "single/best.zip", "environment": config["environment"],
                        "score": best["score"], "step": best["step"]}
            write_json(out / "selection.json", selected)
            compare(out, out / selected["checkpoint"], args.trial21_checkpoint, settings, panel, config)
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
