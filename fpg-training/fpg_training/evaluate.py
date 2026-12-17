"""Evaluate SAC and baseline hints on matched held-out cases and select a checkpoint."""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

from stable_baselines3 import SAC

from .environment import FloorPlanEnv
from .experiments import run_case, summarize, write_json
from .presentation import Progress, quiet_expected_outcomes, table
from .train import file_hash


def evaluate_case(env, model, row, seed):
    started = time.perf_counter()
    observation, _ = env.reset(seed=seed, options={"scenario_id": row["id"], "solver_seed": seed})
    action, _ = model.predict(observation, deterministic=True)
    _, reward, terminated, truncated, info = env.step(action)
    if not terminated or truncated:
        raise RuntimeError("Evaluation did not finish in one step")
    return {"scenario_id": row["id"], "split": row["split"], "seed": seed, "strategy": "policy",
            "status": "unsuccessful" if info["solver_status"] in ("unknown", "infeasible") else "completed",
            "solver_status": info["solver_status"], "attempt_count": info["attempt_count"],
            "solver_duration_ms": info["solver_duration_ms"], "first_feasible_seconds": info["first_feasible_seconds"],
            "evaluation_status": info["evaluation_status"], "passed_critical": info["passed_critical"],
            "total_score": info["total_score"], "reward": reward, "error": None,
            "evaluation_error": None, "opening_error": None, "elapsed_seconds": time.perf_counter() - started}


def rank(summary):
    quality = summary["mean_valid_score"]
    timing = summary["first_feasible_median_seconds"]
    return (summary["feasible"], summary["critical_pass"],
            quality if quality is not None else -math.inf,
            -timing if timing is not None else -math.inf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("run")
    evaluate.add_argument("--run", type=Path, required=True)
    evaluate.add_argument("--checkpoint", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--seeds", type=int, nargs="+", default=[42])
    select = sub.add_parser("select-best")
    select.add_argument("--run", type=Path, required=True)
    select.add_argument("--evaluations", type=Path, nargs="+", required=True)
    select.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        checkpoint = args.checkpoint.resolve()
        if checkpoint.parent != (args.run / "checkpoints").resolve() or not checkpoint.is_dir() or checkpoint.name.endswith(".partial"):
            parser.error("checkpoint must be a completed checkpoint inside the run")
        if not args.seeds or len(set(args.seeds)) != len(args.seeds) or any(s < 0 or s >= 2**31 - 1 for s in args.seeds):
            parser.error("seeds must be distinct integers from 0 through 2147483646")
        catalogue_path = args.run / "catalogue.json"
        catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
        run = json.loads((args.run / "run.json").read_text(encoding="utf-8"))
        metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
        if "sha256" in metadata and (file_hash(checkpoint / "model.zip") != metadata["sha256"]["model.zip"] or file_hash(catalogue_path) != metadata["catalogue_sha256"]):
            raise ValueError("Checkpoint model or catalogue hash does not match")
        env = FloorPlanEnv(catalogue, split="held_out")
        if list(env.room_ids) != run["room_ids"] or env.normalization != run["normalization"]:
            raise ValueError("Run catalogue does not match its saved observation contract")
        model = SAC.load(checkpoint / "model.zip", device=run["device"])
        if model.num_timesteps != metadata["step"] or model.observation_space != env.observation_space or model.action_space != env.action_space:
            raise ValueError("Checkpoint does not match its metadata or environment spaces")
        rows = env.scenarios
        args.output.mkdir(parents=True, exist_ok=False)
        settings = {"checkpoint": str(checkpoint), "model_sha256": file_hash(checkpoint / "model.zip"),
                    "catalogue_sha256": file_hash(catalogue_path), "seeds": args.seeds,
                    "scenario_ids": [r["id"] for r in rows], "split": "held_out",
                    "strategies": ["none", "random", "grid", "policy"], "step": metadata["step"]}
        write_json(args.output / "evaluation.json", settings)
        records = []
        try:
            with (args.output / "results.jsonl").open("x", encoding="utf-8") as file, Progress(len(rows)*len(args.seeds)*4) as progress, quiet_expected_outcomes():
                for row in rows:
                    for seed in args.seeds:
                        for strategy in settings["strategies"]:
                            progress.update(f"{row['id']} seed={seed} {strategy} running")
                            record = (evaluate_case(env, model, row, seed) if strategy == "policy"
                                      else run_case(catalogue, row, seed, strategy))
                            file.write(json.dumps(record, allow_nan=False) + "\n")
                            file.flush()
                            records.append(record)
                            progress.update(f"{row['id']} seed={seed} {strategy}: {record['solver_status']}", len(records))
        finally:
            env.close()
        summary = summarize(records)
        write_json(args.output / "summary.json", summary)
        table(("Strategy", "Cases", "Feasible", "Critical pass", "Quality", "First median s", "Unknown", "Errors"),
              [(name, s["cases"], s["feasible"], s["critical_pass"], s["mean_valid_score"],
                s["first_feasible_median_seconds"], s["unknown"], s["errors"]) for name, s in summary.items()])
        print(f"Evaluation saved to {args.output}")
        return
    expected_hash = file_hash(args.run / "catalogue.json")
    candidates, comparison = [], None
    for directory in args.evaluations:
        data = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
        summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
        checkpoint = Path(data["checkpoint"])
        if (data["catalogue_sha256"] != expected_hash or checkpoint.parent.resolve() != (args.run / "checkpoints").resolve()
                or file_hash(checkpoint / "model.zip") != data["model_sha256"]):
            raise ValueError("Evaluation does not match the run catalogue and checkpoint")
        key = (tuple(data["scenario_ids"]), tuple(data["seeds"]), tuple(data["strategies"]))
        if comparison is not None and key != comparison:
            raise ValueError("Evaluations must use identical ordered cases, seeds and strategies")
        comparison = key
        expected = len(key[0]) * len(key[1])
        records = [json.loads(line) for line in (directory / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        actual = [(r["scenario_id"], r["seed"], r["strategy"]) for r in records]
        required = {(scenario, seed, strategy) for scenario in key[0] for seed in key[1] for strategy in key[2]}
        if len(actual) != len(required) or set(actual) != required or summarize(records) != summary:
            raise ValueError("Evaluation records do not match the reported summary")
        if set(summary) != set(key[2]) or any(s["cases"] != expected or s["errors"] or s["model_invalid"] or s["no_solver_status"] for s in summary.values()):
            raise ValueError("Evaluation is incomplete or contains operational errors")
        candidates.append((rank(summary["policy"]), data, directory))
    best = max(candidates, key=lambda item: (item[0], -item[1]["step"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump({"checkpoint": best[1]["checkpoint"], "evaluation": str(best[2]),
                   "selection_order": ["feasible", "critical_pass", "mean_valid_score", "first_feasible_median_seconds"],
                   "policy_summary": json.loads((best[2] / "summary.json").read_text(encoding="utf-8"))["policy"]}, file, indent=2)
        file.write("\n")
    print(f"Best checkpoint: {best[1]['checkpoint']} (selection saved to {args.output})")


if __name__ == "__main__":
    main()
