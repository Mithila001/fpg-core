"""Matched evaluator-only refinement on the frozen validation panel."""

from dataclasses import replace
from pickle import UnpicklingError
from statistics import fmean
from time import perf_counter
from zipfile import BadZipFile

from stable_baselines3 import PPO

from .environment import EnvConfig, HintEnv, summarize_behavior
from .training import new_model, rollout, write_json
from .workflow import write_csv


def compare(path, checkpoint, previous, settings, scenarios, config):
    options = config["comparison"]
    ppo, seed = config["ppo"], config["training"]["seed"]
    environment = replace(EnvConfig(**config["environment"]), steps_per_object=options["steps_per_object"])
    env = HintEnv(settings, scenarios, "validation", environment, diagnostics=True)
    started = perf_counter()
    rows, episodes = [], {}
    status = "failed"
    previous_status = "not requested"
    try:
        models = {"random": None, "greedy": None,
                  "untrained_ppo": new_model(env, ppo, seed),
                  "trained_ppo": PPO.load(checkpoint, env=env, device=ppo["device"])}
        if previous is not None:
            try:
                models["trial21"] = PPO.load(previous, env=env, device=ppo["device"])
                previous_status = "included"
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError,
                    ImportError, BadZipFile, EOFError, UnpicklingError) as exc:
                previous_status = f"skipped: {type(exc).__name__}: {exc}"
        episodes = {name: [] for name in models}
        for index, scenario in enumerate(scenarios, 1):
            count = min(scenario["choices"], key=lambda value: (abs(value - options["hallway_count"]), value))
            for guided in options["guided"]:
                for case_seed in options["seeds"]:
                    case = {"scenario": scenario["id"], "seed": case_seed,
                            "initialization": "zone_guided" if guided else "fully_random",
                            "specification_id": scenario["choices"][count].identity, "hallway_count": count}
                    for name, model in models.items():
                        start = perf_counter()
                        result = rollout(model, env, scenario_id=scenario["id"], seed=case_seed,
                                         guided=guided, count=count, greedy=name == "greedy")
                        seconds = perf_counter() - start
                        if name == "random":
                            initial = result["initial_score"]
                            rows.append({**case, "strategy": "initial", "initial_score": initial,
                                         "best_score": initial, "final_score": initial, "improvement": 0,
                                         "critical_score": env.initial["critical_score"],
                                         "functional_score": env.initial["functional_score"],
                                         "seconds": 0, "evaluator_calls": 1})
                        rows.append({**case, "strategy": name, "initial_score": result["initial_score"],
                                     "best_score": result["score"], "final_score": result["final_score"],
                                     "improvement": result["improvement"],
                                     "critical_score": result["critical_score"],
                                     "functional_score": result["functional_score"],
                                     "seconds": seconds, "evaluator_calls": 1 + result["adjustments"]})
                        episodes[name].append(result)
            print(f"Refinement comparison: {index}/{len(scenarios)} scenarios", flush=True)
        status = "completed"
    except KeyboardInterrupt:
        status = "interrupted"
        raise
    finally:
        env.close()
        comparisons, paired = summarize(rows)
        if rows:
            write_csv(path / "refinement.csv", rows)
        write_json(path / "refinement.json", {
            "status": status, "seconds": perf_counter() - started, "scenarios": len(scenarios),
            "previous_trial21": previous_status,
            "comparisons": comparisons, "paired_trained_ppo": paired,
            "behavior": {name: summarize_behavior(data) for name, data in episodes.items()},
        })


def summarize(rows):
    comparisons, paired = {}, {}
    for initialization in dict.fromkeys(row["initialization"] for row in rows):
        strategies = {}
        for row in rows:
            if row["initialization"] == initialization:
                strategies.setdefault(row["strategy"], {})[row["scenario"], row["seed"]] = row
        comparisons[initialization], paired[initialization] = {}, {}
        trained = strategies.get("trained_ppo", {})
        for name, cases in strategies.items():
            metrics = cases.values()
            comparisons[initialization][name] = {
                "cases": len(cases),
                **{key: fmean(row[key] for row in metrics) for key in
                   ("initial_score", "best_score", "final_score", "improvement", "critical_score",
                    "functional_score", "seconds", "evaluator_calls")},
                "improved_pct": 100 * fmean(row["improvement"] > 0 for row in metrics),
                "unchanged_pct": 100 * fmean(row["improvement"] == 0 for row in metrics),
            }
            differences = [trained[key]["improvement"] - row["improvement"]
                           for key, row in cases.items() if key in trained]
            if name != "trained_ppo" and differences:
                paired[initialization][name] = {
                    "pairs": len(differences), "mean_delta": fmean(differences),
                    "wins": sum(delta > 0 for delta in differences),
                    "ties": sum(delta == 0 for delta in differences),
                    "losses": sum(delta < 0 for delta in differences),
                }
    return comparisons, paired
