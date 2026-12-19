"""Run or resume single-environment SAC training against a frozen catalogue."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import pickle
import platform
import random
import subprocess
import sys
import time
import uuid
from collections import deque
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
        self.recent = deque(maxlen=100)

    def _on_step(self):
        info = self.locals["infos"][0]
        reward = float(self.locals["rewards"][0])
        record = {"segment": self.segment, "step": self.num_timesteps, "reward": reward,
                  **{key: value for key, value in info.items() if key != "terminal_observation"}}
        self.records.write(json.dumps(record, allow_nan=False) + "\n")
        self.records.flush()
        self.recent.append(info)
        n = len(self.recent)
        valid = [x["total_score"] for x in self.recent if x["passed_critical"] is True and x["total_score"] is not None]
        times = [x["first_feasible_seconds"] for x in self.recent if x["first_feasible_seconds"] is not None]
        self.progress.context = (f"| last {n} critical {sum(x['passed_critical'] is True for x in self.recent)/n:.0%} "
                                 f"feasible {sum(x['solver_status'] in ('feasible', 'optimal') for x in self.recent)/n:.0%} "
                                 f"quality {sum(valid)/len(valid):.1f}" if valid else
                                 f"| last {n} critical {sum(x['passed_critical'] is True for x in self.recent)/n:.0%} "
                                 f"feasible {sum(x['solver_status'] in ('feasible', 'optimal') for x in self.recent)/n:.0%} quality n/a")
        self.progress.context += f" first-feasible {sum(times)/len(times):.1f}s" if times else " first-feasible n/a"
        elapsed = time.monotonic() - self.progress.started
        self.progress.context += f" | {self.num_timesteps - self.progress.start_step:.0f} episodes / {elapsed:.0f}s"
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


def repository_revision():
    try:
        result = subprocess.run(["git", "-c", f"safe.directory={Path(__file__).resolve().parents[2].as_posix()}",
                                 "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[2],
                                capture_output=True, text=True, check=True,
                                env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull})
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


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
    metadata = {"step": model.num_timesteps, "gradient_updates": model._n_updates,
               "sha256": digests, "catalogue_sha256": catalogue_hash,
               "python": sys.version, "platform": platform.platform(), "revision": repository_revision(),
               "versions": {name: importlib.metadata.version(name)
               for name in ("stable-baselines3", "torch", "gymnasium", "numpy", "fpg-core", "fpg-lab", "fpg-training")}}
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    if run.get("catalogue_version") == 2:
        metadata.update(action_decoder_version=run["action_decoder_version"], training=run["training"])
    write_json(temporary / "checkpoint.json", metadata)
    temporary.rename(final)
    return final


def train(model, run_dir, steps, checkpoint_every, validation_every=None):
    start = model.num_timesteps
    def validate(step):
        subprocess.run([sys.executable, "-m", "fpg_training.validation", str(run_dir), str(step)], check=True)

    if validation_every and start and start % validation_every == 0:
        validate(start)
    progress = Progress(steps, f"| solver limit {model.get_env().get_attr('catalogue')[0]['config']['solver']['initial_time_limit']}s")
    progress.start_step = start
    with (run_dir / "episodes.jsonl").open("a", encoding="utf-8") as records, progress:
        callback = EpisodeLogger(records, progress, uuid.uuid4().hex)
        remaining = steps
        while remaining:
            chunk = min(checkpoint_every, remaining)
            if validation_every:
                chunk = min(chunk, checkpoint_every - model.num_timesteps % checkpoint_every,
                            validation_every - model.num_timesteps % validation_every)
            progress.update(f"training from step {model.num_timesteps}", model.num_timesteps - start)
            model.learn(total_timesteps=chunk, reset_num_timesteps=False, callback=callback,
                        tb_log_name="SAC", log_interval=1)
            checkpoint = save_checkpoint(model, run_dir)
            print(f"Checkpoint saved: {checkpoint}", flush=True)
            if validation_every and model.num_timesteps % validation_every == 0:
                validate(model.num_timesteps)
            remaining -= chunk
    print(f"Completed {steps} steps in {time.monotonic() - progress.started:.1f}s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("--catalogue", type=Path, required=True)
    start.add_argument("--output", type=Path, required=True)
    start.add_argument("--steps", type=int, help="Override the episode count frozen in the catalogue")
    start.add_argument("--checkpoint-every", type=int)
    start.add_argument("--learning-starts", type=int)
    start.add_argument("--batch-size", type=int)
    start.add_argument("--buffer-size", type=int)
    start.add_argument("--validation-every", type=int)
    start.add_argument("--validation-seeds", type=int, nargs="+")
    start.add_argument("--validation-scenario-ids", nargs="+")
    resume = sub.add_parser("resume")
    resume.add_argument("--run", type=Path, required=True)
    resume.add_argument("--checkpoint", type=Path)
    resume.add_argument("--steps", type=int, required=True)
    resume.add_argument("--checkpoint-every", type=int)
    args = parser.parse_args()
    if args.command == "start":
        catalogue = json.loads(args.catalogue.read_text(encoding="utf-8"))
        v2 = catalogue.get("version") == 2
        config = catalogue["config"]["training"]
        if args.steps is None:
            args.steps = config.get("episodes")
        if type(args.steps) is not int or args.steps <= 0:
            start.error("supply positive --steps or a catalogue with a positive training.episodes")
        for key, default in (("checkpoint_every", 100), ("learning_starts", 100), ("batch_size", 256), ("buffer_size", 100000)):
            if getattr(args, key) is None:
                setattr(args, key, config.get(key, default))
        if args.checkpoint_every <= 0 or args.learning_starts < 0 or args.batch_size < 1 or args.buffer_size < 1:
            parser.error("training intervals and sizes must be valid positive integers")
        if (config["algorithm"] != "SAC" or config["policy"] != "MlpPolicy"
                or config["num_envs"] != 1 or not math.isfinite(config["gamma"]) or config["gamma"] != 0):
            parser.error("Expected SAC, MlpPolicy, one environment and gamma=0")
        env = FloorPlanEnv(catalogue, split="train")
        sac_options, training = {}, {}
        if v2:
            sac_options = {key: config[key] for key in ("learning_rate", "train_freq", "gradient_steps", "ent_coef")}
            if (config["device"] != "cpu" or sac_options["ent_coef"] != "auto" or sac_options["train_freq"] != 1
                    or not math.isfinite(sac_options["learning_rate"]) or sac_options["learning_rate"] <= 0
                    or any(type(sac_options[key]) is not int or sac_options[key] <= 0
                           for key in ("train_freq", "gradient_steps"))):
                parser.error("V2 requires CPU, automatic entropy, one-step train frequency and positive SAC settings")
            interval = args.validation_every if args.validation_every is not None else config["validation_every"]
            seeds = args.validation_seeds or config["validation_seeds"]
            ids = [row["id"] for row in catalogue["scenarios"] if row["split"] == "validation"]
            selected = args.validation_scenario_ids or ids
            if (type(interval) is not int or interval <= 0 or not selected or len(set(selected)) != len(selected)
                    or not set(selected) <= set(ids) or not seeds or len(set(seeds)) != len(seeds)
                    or any(type(seed) is not int or not 0 <= seed < 2**31 - 1 for seed in seeds)):
                parser.error("V2 validation requires a positive interval, validation cases and distinct solver seeds")
            training = dict(sac_options, validation_every=interval, validation_seeds=seeds,
                            validation_scenario_ids=selected, policy=config["policy"], num_envs=config["num_envs"],
                            **{key: config[key] for key in ("algorithm", "device", "gamma", "seed")},
                            **{key: getattr(args, key) for key in ("learning_starts", "batch_size", "buffer_size", "checkpoint_every")})
        elif any(value is not None for value in (args.validation_every, args.validation_seeds, args.validation_scenario_ids)):
            parser.error("Periodic validation requires a V2 catalogue")
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "checkpoints").mkdir()
        write_json(args.output / "catalogue.json", catalogue)
        run = {"algorithm": "SAC", "seed": config["seed"], "device": config["device"],
                   "gamma": config["gamma"], "learning_starts": args.learning_starts, "batch_size": args.batch_size,
                   "buffer_size": args.buffer_size,
                   "checkpoint_every": args.checkpoint_every, "revision": repository_revision(), "platform": platform.platform(),
                   "room_ids": list(env.room_ids), "normalization": env.normalization}
        if v2:
            run.update(catalogue_version=2, action_decoder_version=catalogue["action_decoder_version"], training=training)
        write_json(args.output / "run.json", run)
        model = SAC("MlpPolicy", env, seed=config["seed"], gamma=config["gamma"], device=config["device"],
                    learning_starts=args.learning_starts, batch_size=args.batch_size,
                    buffer_size=args.buffer_size,
                    tensorboard_log=str(args.output / "tensorboard") if catalogue["config"]["output"]["tensorboard_enabled"] else None,
                    verbose=1, **sac_options)
        run_dir = args.output
    else:
        if args.steps <= 0:
            resume.error("steps must be positive")
        run_dir = args.run
        if args.checkpoint is None:
            available = sorted(p for p in (run_dir / "checkpoints").glob("step-*")
                               if p.is_dir() and p.name[5:].isdigit())
            if not available:
                parser.error("no completed checkpoints found in the run")
            checkpoint = available[-1].resolve()
        else:
            checkpoint = args.checkpoint.resolve()
        if checkpoint.parent != (run_dir / "checkpoints").resolve() or not checkpoint.is_dir() or checkpoint.name.endswith(".partial"):
            parser.error("checkpoint must be a completed checkpoint inside the run")
        catalogue = json.loads((run_dir / "catalogue.json").read_text(encoding="utf-8"))
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        if args.checkpoint_every is None:
            args.checkpoint_every = run.get("checkpoint_every", 100)
        env = FloorPlanEnv(catalogue, split="train")
        if list(env.room_ids) != run["room_ids"] or env.normalization != run["normalization"]:
            raise ValueError("Run catalogue does not match its saved observation contract")
        metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
        if catalogue.get("version") == 2 or run.get("catalogue_version") == 2:
            decoder = catalogue.get("action_decoder_version")
            if (catalogue.get("version") != 2 or run.get("catalogue_version") != 2 or "sha256" not in metadata
                    or not decoder or not decoder == run.get("action_decoder_version") == metadata.get("action_decoder_version")
                    or metadata.get("training") != run.get("training")
                    or args.checkpoint_every != run["training"]["checkpoint_every"]):
                raise ValueError("V2 resume requires the original decoder, training settings and checkpoint cadence")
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
    if args.checkpoint_every <= 0:
        parser.error("checkpoint interval must be positive")
    print(f"Training SAC on {config if args.command == 'start' else run}; solver {catalogue['config']['solver']}", flush=True)
    try:
        options = {"validation_every": run["training"]["validation_every"]} if run.get("catalogue_version") == 2 else {}
        train(model, run_dir, args.steps, args.checkpoint_every, **options)
    finally:
        env.close()


if __name__ == "__main__":
    main()
