"""Validate a saved V2 policy in a separate process and update the best reference."""
from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path

from stable_baselines3 import SAC

from .environment import FloorPlanEnv
from .evaluate import evaluate_case, rank
from .experiments import summarize, valid_attempt, write_json
from .train import file_hash


def validate_checkpoint(run_dir, step):
    started = time.perf_counter()
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    catalogue_path = run_dir / "catalogue.json"
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    training = run["training"]
    if step <= 0 or step % training["validation_every"]:
        raise ValueError("Checkpoint is outside the frozen validation schedule")
    ids, seeds = training["validation_scenario_ids"], training["validation_seeds"]
    decoder = catalogue["action_decoder_version"]
    catalogue_hash = file_hash(catalogue_path)
    name = f"step-{step:012d}"
    root = run_dir / "validation"
    root.mkdir(exist_ok=True)
    output = root / name
    expected = {(row_id, seed, "policy") for row_id in ids for seed in seeds}

    def provenance(checkpoint_name):
        checkpoint = run_dir / "checkpoints" / checkpoint_name
        metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
        model_hash = file_hash(checkpoint / "model.zip")
        if (metadata["catalogue_sha256"] != catalogue_hash or metadata["sha256"]["model.zip"] != model_hash
                or metadata["action_decoder_version"] != decoder or metadata["training"] != training
                or f"step-{metadata['step']:012d}" != checkpoint_name):
            raise ValueError("Validation checkpoint does not match its frozen model and run")
        return {"step": metadata["step"], "checkpoint": f"checkpoints/{checkpoint_name}", "model_sha256": model_hash,
                "catalogue_sha256": catalogue_hash, "split": "validation", "action_decoder_version": decoder,
                "scenario_ids": ids, "seeds": seeds, "strategies": ["policy"]}

    current = provenance(name)
    if not output.exists():
        partial = root / f"{name}-{uuid.uuid4().hex}.partial"
        partial.mkdir()
        write_json(partial / "evaluation.json", current)
        env = FloorPlanEnv(catalogue, split="validation")
        try:
            model = SAC.load(run_dir / current["checkpoint"] / "model.zip", device=run["device"])
            if (model.num_timesteps != step or model.observation_space != env.observation_space
                    or model.action_space != env.action_space):
                raise ValueError("Validation model does not match its step or environment")
            rows = {row["id"]: row for row in env.scenarios}
            records = []
            with (partial / "results.jsonl").open("x", encoding="utf-8") as file:
                for row_id in ids:
                    for seed in seeds:
                        print(f"Validation step {step}: {row_id} seed={seed}", flush=True)
                        record = evaluate_case(env, model, rows[row_id], seed)
                        file.write(json.dumps(record, allow_nan=False) + "\n")
                        file.flush()
                        records.append(record)
            summary = summarize(records)
            if summary["policy"]["errors"]:
                raise ValueError("Validation returned invalid or operationally failed attempts")
            write_json(partial / "summary.json", summary)
            write_json(partial / "evaluation.json", dict(current, elapsed_seconds=time.perf_counter() - started))
            partial.rename(output)
        finally:
            env.close()
        if catalogue["config"]["output"]["tensorboard_enabled"]:
            from torch.utils.tensorboard import SummaryWriter

            policy = summary["policy"]
            with SummaryWriter(str(run_dir / "tensorboard" / "validation")) as writer:
                writer.add_scalar("validation/critical_pass_rate", policy["critical_pass"] / policy["cases"], step)
                writer.add_scalar("validation/feasibility_rate", policy["feasible"] / policy["cases"], step)
                writer.add_scalar("validation/elapsed_seconds", time.perf_counter() - started, step)
                for key in ("mean_valid_score", "first_feasible_median_seconds"):
                    if policy[key] is not None:
                        writer.add_scalar(f"validation/{key}", policy[key], step)

    candidates = []
    for directory in root.glob("step-*"):
        if not directory.is_dir() or not directory.name[5:].isdigit():
            continue
        data = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
        manifest = provenance(directory.name)
        if any(data.get(key) != value for key, value in manifest.items()) or data["step"] % training["validation_every"]:
            raise ValueError("Completed validation does not match the frozen cases, seeds or model")
        records = [json.loads(line) for line in (directory / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        actual = {(row["scenario_id"], row["seed"], row["strategy"]) for row in records}
        if (actual != expected or len(records) != len(expected)
                or any(not valid_attempt(row, "validation", decoder) for row in records)):
            raise ValueError("Completed validation contains incomplete or invalid results")
        calculated = summarize(records)
        if calculated != json.loads((directory / "summary.json").read_text(encoding="utf-8")) or calculated["policy"]["errors"]:
            raise ValueError("Completed validation summary does not match successful evaluation records")
        candidates.append((data, calculated["policy"], directory))
    data, policy, directory = max(candidates, key=lambda item: (rank(item[1]), -item[0]["step"]))
    temporary = run_dir / f"best-{uuid.uuid4().hex}.partial"
    write_json(temporary, dict(data, policy_summary=policy, evaluation=f"validation/{directory.name}"), exclusive=True)
    temporary.replace(run_dir / "best.json")
    print(f"Validation complete at step {step}. Best checkpoint: {data['checkpoint']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("step", type=int)
    args = parser.parse_args()
    validate_checkpoint(args.run, args.step)
