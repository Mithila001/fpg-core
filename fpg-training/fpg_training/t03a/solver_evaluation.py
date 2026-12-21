
"""Matched MA2 solver evaluation after checkpoint selection."""

from copy import deepcopy
from dataclasses import replace
from hashlib import file_digest
from statistics import StatisticsError, correlation, fmean
from time import monotonic, perf_counter

import numpy as np
from stable_baselines3 import PPO
import torch

from .environment import EnvConfig, HintEnv, initialize, score
from .catalogue import scenario_panel
from .pipeline import execute_generation
from .preparation import generation_profile
from .serialization import to_jsonable
from .settings import system_settings
from .training import freeze, read_json, rollout, write_json

STRATEGIES = {
    "none": (None, False), "zoning": (None, True),
    "random": ("random", False), "zone_random": ("random", True),
    "rl": ("rl", False), "zone_rl": ("rl", True),
}


def solver_profile(zoning, workers):
    document = deepcopy(system_settings())
    section = document["floor_plan_solver"]["initial"]
    section["solver"]["num_search_workers"] = workers
    next(c for c in section["hard_constraints"] if c["key"] == "room_zoning")["settings"]["enabled"] = zoning
    return generation_profile(document).payload


def evaluate_checkpoint(path, checkpoint, settings, scenarios, config, *, split="test", deadline=None):
    options = config["solver"]
    if split not in ("test", "development"):
        raise ValueError("Solver evaluation requires the independent test or development split")
    source_split = "test" if split == "test" else "validation"
    excluded = set(options.get("exclude_scenarios", ()))
    if options.get("diverse_panel", False):
        panel = scenario_panel(scenarios, source_split, options["scenario_limit"], excluded=excluded)
    else:
        panel = [s for s in scenarios if s["split"] == source_split and s["id"] not in excluded][
            :options["scenario_limit"]]
    if not panel or not options["seeds"]:
        raise ValueError("The solver panel is empty")
    profiles = {zoning: solver_profile(zoning, options["workers"]) for zoning in (False, True)}
    checkpoint = checkpoint.resolve()
    with checkpoint.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    freeze(path / "evaluation.json", {"checkpoint_sha256": digest, "settings": options, "split": split,
                                     "environment": config["environment"], "validation": config["validation"],
                                     "scenarios": [s["id"] for s in panel]})
    torch.set_num_threads(config["training"]["torch_threads"])
    model = PPO.load(checkpoint, device=config["ppo"]["device"])
    environment = replace(EnvConfig(**config["environment"]),
                          steps_per_object=options["steps_per_object"])
    env = HintEnv(settings, scenarios, source_split, environment)
    strategies = dict(STRATEGIES)
    if options["agent_select_hallways"]:
        strategies["zone_rl_agent_hallways"] = ("rl", True)
    rows = [read_json(record)["metrics"] for record in sorted((path / "cases").glob("*.json"))]
    status = "completed"
    try:
        for scenario in panel:
            fixed = options["hallway_count"]
            if fixed not in scenario["choices"]:
                fixed = min(scenario["choices"], key=lambda value: (abs(value - fixed), value))
            for seed in options["seeds"]:
                for strategy, (hints, zoning) in strategies.items():
                    case_id = f"{scenario['id']}-{seed}-{strategy}"
                    record = path / "cases" / f"{case_id}.json"
                    if record.exists():
                        continue
                    if deadline is not None and monotonic() >= deadline:
                        raise TimeoutError("Solver evaluation budget exhausted")
                    start = perf_counter()
                    count, points, hint_score, inference = fixed, None, None, None
                    if hints == "rl":
                        hint_start = perf_counter()
                        rollout(model, env, scenario_id=scenario["id"], seed=seed, guided=zoning,
                                count=None if strategy.endswith("agent_hallways") else fixed, deadline=deadline)
                        inference = perf_counter() - hint_start
                        count, points, hint_score = env.count, env.best_points, env.best["score"]
                    prepared = scenario["choices"][count]
                    if hints == "random":
                        points = initialize(prepared, settings, np.random.default_rng(seed), zoning)
                        hint_score = score(prepared, points, settings)["score"]
                    snapshot = {
                        "configuration": profiles[zoning],
                        "input": {"specification": to_jsonable(prepared.specification)},
                        "coverage": {"minimum_ratio": profiles[zoning]["ma2"]["minimum_coverage_ratio"]},
                        "initial_time_limit": options["seconds"], "random_seed": seed,
                        "hallway_selection": {"mode": "fixed"},
                        "maximum_attempts": options["attempts"], "refinement_rounds": options["refinements"],
                    }
                    hint_points = {r["room_id"]: [r["x"], r["y"]] for r in points} if points else None
                    if deadline is not None:
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise TimeoutError("Solver evaluation budget exhausted")
                        # Start full matched runs only. Changing the last case's limit biases comparisons.
                        if remaining < options["seconds"] * (options["attempts"] + options["refinements"]):
                            raise TimeoutError("Remaining budget cannot cover a matched solver run")
                    result = execute_generation(snapshot, collect_diagnostics=False, hint_points=hint_points)
                    attempts = result.get("attempts", [])
                    plan = result.get("floor_plan")
                    evaluation = (result.get("evaluation") or {}).get("result") or {}
                    last = attempts[-1] if attempts else {}
                    operational = (not attempts or last["status"] == "model_invalid"
                                   or result.get("opening_error") or result.get("evaluation_error")
                                   or (result["status"] == "failed" and last["status"] not in ("unknown", "infeasible")))
                    row = {"scenario": scenario["id"], "strategy": strategy, "seed": seed,
                           "hallway_count": count, "width": prepared.floor.width, "length": prepared.floor.length,
                           "specification_id": prepared.identity, "solver_status": last.get("status"),
                           "feasible": plan is not None, "passed_critical": evaluation.get("passed_critical"),
                           "quality": evaluation.get("total_score"), "hint_score": hint_score,
                           "attempts": len(attempts), "operational_error": bool(operational),
                           "first_feasible_seconds": (last.get("details") or {}).get("first_feasible_seconds"),
                           "solver_seconds": (sum(a["duration_ms"] for a in attempts) +
                                              sum(s["duration_ms"] for s in result.get("stages", [])
                                                  if s["name"].startswith("Refine"))) / 1000,
                           "inference_seconds": inference, "generation_seconds": perf_counter() - start}
                    if row["first_feasible_seconds"] is not None:
                        row["first_feasible_seconds"] += sum(a["duration_ms"] for a in attempts[:-1]) / 1000
                    write_json(record, {"metrics": row, "floor_plan": to_jsonable(plan), "hint_points": points,
                                        "error": result.get("error"), "opening_error": result.get("opening_error"),
                                        "evaluation_error": result.get("evaluation_error")})
                    rows.append(row)
                    print(f"{case_id}: {row['solver_status']}", flush=True)
    except (TimeoutError, KeyboardInterrupt):
        status = "interrupted"
        raise
    except Exception:
        status = "failed"
        raise
    finally:
        env.close()
        write_json(path / "summary.json", {"status": status, "planned": len(panel) * len(options["seeds"]) * len(strategies),
                                            "completed": len(rows), "comparisons": summarize(rows), "rows": rows})


def summarize(rows):
    def mean(values):
        return fmean(values) if values else None

    def association(data, key):
        pairs = [(r["hint_score"], float(r[key])) for r in data
                 if r["hint_score"] is not None and r[key] is not None]
        try:
            coefficient = correlation(*zip(*pairs)) if pairs else None
        except StatisticsError:
            coefficient = None
        return {"pearson": coefficient, "pairs": len(pairs)}

    result = {}
    for strategy in dict.fromkeys(r["strategy"] for r in rows):
        cases = [r for r in rows if r["strategy"] == strategy]
        clean = [r for r in cases if not r["operational_error"]]
        valid = [r for r in clean if r["feasible"] and r["passed_critical"] is True]
        result[strategy] = {"cases": len(cases), "errors": len(cases) - len(clean),
                            "feasibility_rate": mean([r["feasible"] for r in clean]),
                            "critical_pass_rate": mean([r["passed_critical"] is True for r in clean]),
                            "valid_quality": mean([r["quality"] for r in valid if r["quality"] is not None]),
                            **{key: mean([r[key] for r in clean if r[key] is not None]) for key in
                               ("first_feasible_seconds", "solver_seconds", "hint_score",
                                "inference_seconds", "generation_seconds")},
                            "hint_vs_feasibility": association(clean, "feasible"),
                            "hint_vs_critical_pass": association(clean, "passed_critical"),
                            "hint_vs_valid_quality": association(valid, "quality"),
                            "hint_vs_first_feasible": association(clean, "first_feasible_seconds")}
    return result
