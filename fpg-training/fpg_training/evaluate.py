"""Evaluate SAC and baseline hints on matched cases and select a checkpoint."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path, PureWindowsPath

from stable_baselines3 import SAC

from .environment import FloorPlanEnv
from .experiments import baseline_strategies, run_case, summarize, valid_attempt, write_json
from .presentation import Progress, quiet_expected_outcomes, table
from .train import file_hash


def evaluate_case(env, model, row, seed):
    started = time.perf_counter()
    observation, _ = env.reset(seed=seed, options={"scenario_id": row["id"], "solver_seed": seed})
    action, _ = model.predict(observation, deterministic=True)
    _, reward, terminated, truncated, info = env.step(action)
    if not terminated or truncated:
        raise RuntimeError("Evaluation did not finish in one step")
    record = {"scenario_id": row["id"], "split": row["split"], "seed": seed, "strategy": "policy",
            "status": "unsuccessful" if info["solver_status"] in ("unknown", "infeasible") else "completed",
            "solver_status": info["solver_status"], "attempt_count": info["attempt_count"],
            "solver_duration_ms": info["solver_duration_ms"], "first_feasible_seconds": info["first_feasible_seconds"],
            "evaluation_status": info["evaluation_status"], "passed_critical": info["passed_critical"],
            "total_score": info["total_score"], "reward": reward, "error": None,
            "evaluation_error": None, "opening_error": None, "elapsed_seconds": time.perf_counter() - started}
    if "action_decoder_version" in info:
        record.update(action_decoder_version=info["action_decoder_version"], hints=info["hints"])
    return record


def rank(summary):
    cases = summary["cases"]
    if cases <= 0:
        raise ValueError("Checkpoint evaluation has no attempts")
    quality = summary["mean_valid_score"]
    timing = summary["first_feasible_median_seconds"]
    return (summary["critical_pass"] / cases,
            quality if quality is not None else -math.inf,
            summary["feasible"] / cases,
            -timing if timing is not None else -math.inf)


def checkpoint_in_run(run, reference):
    """Resolve current relative references and legacy Windows absolute paths."""
    name = PureWindowsPath(str(reference)).name
    if not name.startswith("step-") or not name[5:].isdigit():
        raise ValueError("Invalid checkpoint reference")
    checkpoint = (run / "checkpoints" / name).resolve()
    if checkpoint.parent != (run / "checkpoints").resolve():
        raise ValueError("Checkpoint is outside the run")
    return checkpoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    evaluate = sub.add_parser("run")
    evaluate.add_argument("--run", type=Path, required=True)
    evaluate.add_argument("--checkpoint", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--seeds", type=int, nargs="+", default=[42])
    evaluate.add_argument("--baseline", type=Path, help="reuse compatible baseline run records")
    evaluate.add_argument("--split", choices=("held_out", "validation", "test"),
                          help="V1: held_out; V2: validation (default) or independent test")
    select = sub.add_parser("select-best")
    select.add_argument("--run", type=Path, required=True)
    select.add_argument("--evaluations", type=Path, nargs="+", required=True)
    select.add_argument("--output", type=Path, required=True)
    batch = sub.add_parser("batch")
    batch.add_argument("--run", type=Path, required=True)
    batch.add_argument("--checkpoints", type=Path, nargs="+", required=True)
    batch.add_argument("--output", type=Path, required=True)
    batch.add_argument("--seeds", type=int, nargs="+", default=[42])
    batch.add_argument("--baseline", type=Path)
    batch.add_argument("--split", choices=("held_out", "validation", "test"),
                       help="V1: held_out; V2: validation (default) or independent test")
    args = parser.parse_args()
    if args.command == "batch":
        names = [path.name for path in args.checkpoints]
        if len(set(names)) != len(names):
            parser.error("checkpoint names must be unique")
        args.output.mkdir(parents=True, exist_ok=False)
        baseline = args.baseline
        for checkpoint in args.checkpoints:
            destination = args.output / checkpoint.name
            command = [sys.executable, "-m", "fpg_training.evaluate", "run", "--run", str(args.run),
                       "--checkpoint", str(checkpoint), "--output", str(destination), "--seeds", *map(str, args.seeds)]
            if args.split:
                command.extend(["--split", args.split])
            if baseline:
                command.extend(["--baseline", str(baseline)])
            subprocess.run(command, check=True)
            baseline = destination
        return
    if args.command == "run":
        checkpoint = args.checkpoint.resolve()
        if checkpoint.parent != (args.run / "checkpoints").resolve() or not checkpoint.is_dir() or checkpoint.name.endswith(".partial"):
            parser.error("checkpoint must be a completed checkpoint inside the run")
        if not args.seeds or len(set(args.seeds)) != len(args.seeds) or any(s < 0 or s >= 2**31 - 1 for s in args.seeds):
            parser.error("seeds must be distinct integers from 0 through 2147483646")
        catalogue_path = args.run / "catalogue.json"
        catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
        v2 = catalogue.get("version") == 2
        split = args.split or ("validation" if v2 else "held_out")
        if split not in (("validation", "test") if v2 else ("held_out",)):
            evaluate.error("V2 catalogues require validation or test; V1 catalogues require held_out")
        baselines = baseline_strategies(catalogue)
        decoder = catalogue.get("action_decoder_version")
        run = json.loads((args.run / "run.json").read_text(encoding="utf-8"))
        metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
        if v2 and ("sha256" not in metadata or run.get("action_decoder_version") != decoder
                   or metadata.get("action_decoder_version") != decoder):
            raise ValueError("V2 checkpoint and run must match the frozen action decoder and carry checkpoint hashes")
        if "sha256" in metadata and (file_hash(checkpoint / "model.zip") != metadata["sha256"]["model.zip"] or file_hash(catalogue_path) != metadata["catalogue_sha256"]):
            raise ValueError("Checkpoint model or catalogue hash does not match")
        env = FloorPlanEnv(catalogue, split=split)
        if list(env.room_ids) != run["room_ids"] or env.normalization != run["normalization"]:
            raise ValueError("Run catalogue does not match its saved observation contract")
        model = SAC.load(checkpoint / "model.zip", device=run["device"])
        if model.num_timesteps != metadata["step"] or model.observation_space != env.observation_space or model.action_space != env.action_space:
            raise ValueError("Checkpoint does not match its metadata or environment spaces")
        rows = env.scenarios
        reused = {}
        if args.baseline:
            source = json.loads((args.baseline / "catalogue.json").read_text(encoding="utf-8"))
            if (any(source.get(key) != catalogue.get(key) for key in (
                    "profile", "room_ids", "versions", "normalization", "action_decoder_version"))
                    or source.get("version", 1) != catalogue.get("version", 1)
                    or source["config"]["solver"] != catalogue["config"]["solver"]
                    or source["config"].get("scenario", {}).get("solver_profile")
                    != catalogue["config"].get("scenario", {}).get("solver_profile")):
                raise ValueError("Baseline catalogue version, profile, solver, room order or decoder contract differs")
            source_rows = {row["id"]: row for row in source["scenarios"]}
            for row in rows:
                old = source_rows.get(row["id"])
                if old is None or any(old.get(key) != row.get(key) for key in ("request", "width", "length", "split")):
                    raise ValueError("Baseline scenarios do not match the selected cases")
            for line in (args.baseline / "results.jsonl").read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                key = (record["scenario_id"], record["seed"], record["strategy"])
                if key in reused:
                    raise ValueError("Baseline contains duplicate records")
                reused[key] = record
            required = {(row["id"], seed, strategy) for row in rows for seed in args.seeds
                        for strategy in baselines}
            if not required.issubset(reused):
                raise ValueError("Baseline does not contain all requested cases and seeds")
            if any(not valid_attempt(reused[key], split, decoder) for key in required):
                raise ValueError("Baseline contains invalid attempt records")
            check = summarize([reused[key] for key in required])
            if any(value["errors"] or value["model_invalid"] or value["no_solver_status"] for value in check.values()):
                raise ValueError("Baseline contains operational errors")
        args.output.mkdir(parents=True, exist_ok=False)
        write_json(args.output / "catalogue.json", catalogue)
        settings = {"checkpoint": f"checkpoints/{checkpoint.name}", "model_sha256": file_hash(checkpoint / "model.zip"),
                    "catalogue_sha256": file_hash(catalogue_path), "seeds": args.seeds,
                    "scenario_ids": [r["id"] for r in rows], "split": split,
                    "strategies": [*baselines, "policy"], "step": metadata["step"],
                    "baseline_source": str(args.baseline) if args.baseline else None}
        if v2:
            settings.update(catalogue_version=2, action_decoder_version=decoder)
        write_json(args.output / "evaluation.json", settings)
        records = []
        try:
            with (args.output / "results.jsonl").open("x", encoding="utf-8") as file, Progress(len(rows) * len(args.seeds) * len(settings["strategies"])) as progress, quiet_expected_outcomes():
                for row in rows:
                    for seed in args.seeds:
                        for strategy in settings["strategies"]:
                            progress.update(f"{row['id']} seed={seed} {strategy} running")
                            key = (row["id"], seed, strategy)
                            record = (evaluate_case(env, model, row, seed) if strategy == "policy"
                                      else reused[key] if args.baseline else run_case(catalogue, row, seed, strategy))
                            file.write(json.dumps(record, allow_nan=False) + "\n")
                            file.flush()
                            records.append(record)
                            progress.update(f"{row['id']} seed={seed} {strategy}: {record['solver_status']}", len(records))
        finally:
            env.close()
        summary = summarize(records)
        write_json(args.output / "summary.json", summary)
        table(("Strategy", "Cases", "Feasible %", "Critical pass %", "Quality", "First median s", "Unknown", "Errors"),
              [(name, s["cases"], f"{100*s['feasible']/s['cases']:.1f}%", f"{100*s['critical_pass']/s['cases']:.1f}%", s["mean_valid_score"],
                s["first_feasible_median_seconds"], s["unknown"], s["errors"]) for name, s in summary.items()])
        print(f"Evaluation saved to {args.output}")
        return
    catalogue_path = args.run / "catalogue.json"
    expected_hash = file_hash(catalogue_path)
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    v2 = catalogue.get("version") == 2
    decoder = catalogue.get("action_decoder_version")
    baseline_strategies(catalogue)
    validation_ids = {row["id"] for row in catalogue["scenarios"] if row["split"] == "validation"}
    candidates, comparison = [], None
    for directory in args.evaluations:
        data = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
        if v2 and (data["split"] != "validation" or data.get("action_decoder_version") != decoder
                   or set(data["scenario_ids"]) != validation_ids):
            raise ValueError("V2 checkpoint selection requires all frozen validation cases and the matching decoder")
        summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
        checkpoint = checkpoint_in_run(args.run, data["checkpoint"])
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
        if v2 and any(not valid_attempt(record, "validation", decoder) for record in records):
            raise ValueError("V2 evaluation contains invalid attempt records")
        if set(summary) != set(key[2]) or any(s["cases"] != expected or s["errors"] or s["model_invalid"] or s["no_solver_status"] for s in summary.values()):
            raise ValueError("Evaluation is incomplete or contains operational errors")
        candidates.append((rank(summary["policy"]), data, directory))
    best = max(candidates, key=lambda item: (item[0], -item[1]["step"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump({"checkpoint": f"checkpoints/{checkpoint_in_run(args.run, best[1]['checkpoint']).name}", "evaluation": str(best[2]),
                   "selection_order": ["critical_pass_rate", "mean_valid_score", "feasibility_rate", "first_feasible_median_seconds"],
                   "policy_summary": json.loads((best[2] / "summary.json").read_text(encoding="utf-8"))["policy"]}, file, indent=2)
        file.write("\n")
    print(f"Best checkpoint: {best[1]['checkpoint']} (selection saved to {args.output})")


if __name__ == "__main__":
    main()
