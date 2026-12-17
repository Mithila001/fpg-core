"""Run or resume single-environment SAC training against a frozen catalogue."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import pickle
import random
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import SAC
from stable_baselines3.common.callbacks import BaseCallback

from .environment import FloorPlanEnv
from .experiments import write_json
from .presentation import Progress


class EpisodeLogger(BaseCallback):
    def __init__(self, records, progress, segment):
        super().__init__()
        self.records = records
        self.progress = progress
        self.segment = segment

    def _on_step(self):
        info = self.locals["infos"][0]
        reward = float(self.locals["rewards"][0])
        record = {"segment": self.segment, "step": self.num_timesteps, "reward": reward,
                  **{key: value for key, value in info.items() if key != "terminal_observation"}}
        self.records.write(json.dumps(record, allow_nan=False) + "\n")
        self.records.flush()
        self.logger.record("floorplan/reward", reward)
        self.logger.record("floorplan/feasible", float(info["solver_status"] in ("feasible", "optimal")))
        self.logger.record("floorplan/critical_pass", float(info["passed_critical"] is True))
        self.logger.record("floorplan/unknown", float(info["solver_status"] == "unknown"))
        for key, value in info["reward_components"].items():
            self.logger.record(f"floorplan/reward_{key}", value)
        if info["first_feasible_seconds"] is not None:
            self.logger.record("floorplan/first_feasible_seconds", info["first_feasible_seconds"])
        if info["total_score"] is not None:
            self.logger.record("floorplan/quality", info["total_score"])
        self.progress.update(f"{info['scenario_id']} {info['solver_status']} reward={reward:.3f}", self.num_timesteps - self.progress.start_step)
        return True


def file_hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def save_checkpoint(model, run_dir):
    checkpoints = run_dir / "checkpoints"
    name = f"step-{model.num_timesteps:012d}"
    final = checkpoints / name
    temporary = checkpoints / (name + ".partial")
    temporary.mkdir(exist_ok=False)
    model.save(temporary / "model.zip")
    model.save_replay_buffer(temporary / "replay_buffer.pkl")
    env = model.get_env().envs[0].unwrapped
    state = {"python": random.getstate(), "numpy": np.random.get_state(),
             "torch": torch.get_rng_state(), "env_rng": env.np_random.bit_generator.state,
             "action_rng": model.action_space.np_random.bit_generator.state,
             "snapshot": getattr(env, "snapshot", None), "scenario": getattr(env, "scenario", None),
             "episode_seed": getattr(env, "episode_seed", None)}
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    with (temporary / "random_state.pkl").open("wb") as file:
        pickle.dump(state, file)
    files = ("model.zip", "replay_buffer.pkl", "random_state.pkl")
    digests = {name: file_hash(temporary / name) for name in files}
    catalogue_hash = file_hash(run_dir / "catalogue.json")
    write_json(temporary / "checkpoint.json", {"step": model.num_timesteps, "gradient_updates": model._n_updates,
               "sha256": digests, "catalogue_sha256": catalogue_hash,
               "python": sys.version, "versions": {name: importlib.metadata.version(name)
               for name in ("stable-baselines3", "torch", "gymnasium", "numpy", "fpg-core", "fpg-lab", "fpg-training")}})
    temporary.rename(final)
    return final


def train(model, run_dir, steps, checkpoint_every):
    start = model.num_timesteps
    progress = Progress(steps, f"| solver limit {model.get_env().get_attr('catalogue')[0]['config']['solver']['initial_time_limit']}s")
    progress.start_step = start
    with (run_dir / "episodes.jsonl").open("a", encoding="utf-8") as records, progress:
        callback = EpisodeLogger(records, progress, uuid.uuid4().hex)
        remaining = steps
        while remaining:
            chunk = min(checkpoint_every, remaining)
            progress.update(f"training from step {model.num_timesteps}", model.num_timesteps - start)
            model.learn(total_timesteps=chunk, reset_num_timesteps=False, callback=callback,
                        tb_log_name="SAC", log_interval=1)
            checkpoint = save_checkpoint(model, run_dir)
            print(f"Checkpoint saved: {checkpoint}", flush=True)
            remaining -= chunk
    print(f"Completed {steps} steps in {time.monotonic() - progress.started:.1f}s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("--catalogue", type=Path, required=True)
    start.add_argument("--output", type=Path, required=True)
    start.add_argument("--steps", type=int, required=True)
    start.add_argument("--checkpoint-every", type=int, default=100)
    start.add_argument("--learning-starts", type=int, default=100)
    start.add_argument("--batch-size", type=int, default=256)
    start.add_argument("--buffer-size", type=int, default=100000)
    resume = sub.add_parser("resume")
    resume.add_argument("--run", type=Path, required=True)
    resume.add_argument("--checkpoint", type=Path, required=True)
    resume.add_argument("--steps", type=int, required=True)
    resume.add_argument("--checkpoint-every", type=int, default=100)
    args = parser.parse_args()
    if args.steps <= 0 or args.checkpoint_every <= 0:
        parser.error("steps and checkpoint interval must be positive")
    if args.command == "start":
        if args.learning_starts < 0 or args.batch_size < 1 or args.buffer_size < 1:
            parser.error("learning-starts must be nonnegative and batch-size and buffer-size positive")
        catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
        config = catalogue["config"]["training"]
        if (config["algorithm"] != "SAC" or config["policy"] != "MlpPolicy"
                or config["num_envs"] != 1 or not math.isfinite(config["gamma"]) or config["gamma"] != 0):
            parser.error("Expected SAC, MlpPolicy, one environment and gamma=0")
        env = FloorPlanEnv(catalogue, split="train")
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "checkpoints").mkdir()
        write_json(args.output / "catalogue.json", catalogue)
        write_json(args.output / "run.json", {"algorithm": "SAC", "seed": config["seed"], "device": config["device"],
                   "gamma": config["gamma"], "learning_starts": args.learning_starts, "batch_size": args.batch_size,
                   "buffer_size": args.buffer_size,
                   "room_ids": list(env.room_ids), "normalization": env.normalization})
        model = SAC("MlpPolicy", env, seed=config["seed"], gamma=config["gamma"], device=config["device"],
                    learning_starts=args.learning_starts, batch_size=args.batch_size,
                    buffer_size=args.buffer_size,
                    tensorboard_log=str(args.output / "tensorboard") if catalogue["config"]["output"]["tensorboard_enabled"] else None,
                    verbose=1)
        run_dir = args.output
    else:
        run_dir = args.run
        checkpoint = args.checkpoint.resolve()
        if checkpoint.parent != (run_dir / "checkpoints").resolve() or not checkpoint.is_dir() or checkpoint.name.endswith(".partial"):
            parser.error("checkpoint must be a completed checkpoint inside the run")
        catalogue = json.loads((run_dir / "catalogue.json").read_text(encoding="utf-8"))
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        env = FloorPlanEnv(catalogue, split="train")
        if list(env.room_ids) != run["room_ids"] or env.normalization != run["normalization"]:
            raise ValueError("Run catalogue does not match its saved observation contract")
        metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
        if "sha256" in metadata:
            if set(metadata["sha256"]) != {"model.zip", "replay_buffer.pkl", "random_state.pkl"}:
                raise ValueError("Checkpoint manifest is incomplete")
            if file_hash(run_dir / "catalogue.json") != metadata["catalogue_sha256"]:
                raise ValueError("Checkpoint catalogue hash does not match run catalogue")
            for name, expected in metadata["sha256"].items():
                if file_hash(checkpoint / name) != expected:
                    raise ValueError(f"Checkpoint file hash mismatch: {name}")
        model = SAC.load(checkpoint / "model.zip", env=env, device=run["device"], force_reset="sha256" not in metadata,
                         tensorboard_log=str(run_dir / "tensorboard") if catalogue["config"]["output"]["tensorboard_enabled"] else None)
        model.load_replay_buffer(checkpoint / "replay_buffer.pkl")
        if model.num_timesteps != metadata["step"] or model._n_updates != metadata["gradient_updates"]:
            raise ValueError("Checkpoint metadata does not match the model")
        existing_steps = [int(p.name.split("-")[1]) for p in (run_dir / "checkpoints").glob("step-*")
                          if p.is_dir() and p.name.split("-")[1].isdigit()]
        if existing_steps and model.num_timesteps != max(existing_steps):
            raise ValueError("Resume requires the latest completed checkpoint")
        if "sha256" in metadata:
            with (checkpoint / "random_state.pkl").open("rb") as file:
                state = pickle.load(file)
            random.setstate(state["python"])
            np.random.set_state(state["numpy"])
            torch.set_rng_state(state["torch"])
            if "cuda" in state and torch.cuda.is_available():
                torch.cuda.set_rng_state_all(state["cuda"])
            env.np_random.bit_generator.state = state["env_rng"]
            model.action_space.np_random.bit_generator.state = state["action_rng"]
            if state["snapshot"] is not None:
                env.snapshot, env.scenario, env.episode_seed = state["snapshot"], state["scenario"], state["episode_seed"]
                model.get_env().envs[0].needs_reset = False
            else:
                model._last_obs = None
    try:
        train(model, run_dir, args.steps, args.checkpoint_every)
    finally:
        env.close()


if __name__ == "__main__":
    main()
