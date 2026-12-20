
"""PPO training and deterministic validation. Neither uses the solver."""

from dataclasses import asdict, replace
from pathlib import Path
from statistics import fmean, pstdev
from time import monotonic, perf_counter, sleep
import json
import os

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
import torch
from torch.utils.tensorboard import SummaryWriter

from .environment import EnvConfig, HintEnv


def publish(temporary, path):
    # Windows can temporarily deny replacing a file held by a scanner or reader.
    for attempt in range(8):
        try:
            os.replace(temporary, path)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 7:
                raise
            sleep(min(.05 * 2**attempt, .5))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    publish(temporary, path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def freeze(path, value):
    if path.exists():
        if read_json(path) != value:
            raise ValueError(f"Run settings changed: {path}")
    else:
        write_json(path, value)


def append_json(path, rows):
    if rows:
        with path.open("a", encoding="utf-8") as stream:
            for row in rows:
                print(json.dumps(row, allow_nan=False), file=stream)


def save_model(path, model):
    temporary = path.with_name(path.stem + ".tmp.zip")
    with temporary.open("wb") as stream:
        model.save(stream)
    publish(temporary, path)


def rollout(model, env, *, scenario_id, seed, guided, count=None, deadline=None):
    obs, _ = env.reset(seed=seed, options={"scenario_id": scenario_id, "guided": guided,
                                          "hallway_count": count})
    done = False
    while not done:
        if deadline is not None and monotonic() >= deadline:
            raise TimeoutError("Rollout budget exhausted")
        action, _ = model.predict(obs, deterministic=True)
        obs, _, done, _, info = env.step(action)
    return info


def validate(model, env, cases, deadline):
    started = perf_counter()
    rows = [rollout(model, env, scenario_id=case, seed=seed, guided=guided, deadline=deadline)
            for case, seed, guided in cases]
    metrics = {key: fmean(row[key] for row in rows)
               for key in ("score", "critical_score", "functional_score", "improvement")}
    return {**metrics, "score_std": pstdev(row["score"] for row in rows),
            "seconds": perf_counter() - started, "episodes": rows}


class Progress(BaseCallback):
    def __init__(self, deadline):
        super().__init__()
        self.deadline = deadline
        self.episodes = []

    def _on_step(self):
        self.episodes.extend({"step": self.num_timesteps, **{key: value for key, value in info.items()
                                                         if key not in ("terminal_observation", "TimeLimit.truncated")}}
                             for info in self.locals["infos"] if "score" in info)
        return self.deadline is None or monotonic() < self.deadline


def train(path: Path, settings, scenarios, config, *, steps=None, seed=None, deadline=None, on_validation=None):
    ppo = config["ppo"]
    run = config["training"]
    environment = EnvConfig(**config["environment"])
    steps = run["steps"] if steps is None else steps
    seed = run["seed"] if seed is None else seed
    interval = run["validation_every"]
    rollout_steps = ppo["n_steps"] * ppo["n_envs"]
    if (steps < rollout_steps or interval < rollout_steps or steps % rollout_steps
            or interval % rollout_steps or ppo["batch_size"] <= 1
            or rollout_steps % ppo["batch_size"]):
        raise ValueError("Training and validation budgets must align with rollouts, and batches must divide rollouts")
    path.mkdir(parents=True, exist_ok=True)
    freeze(path / "training.json", {"seed": seed, "steps": steps, "ppo": ppo,
                                     "environment": asdict(environment),
                                     "validation": config["validation"], "validation_every": interval})
    torch.set_num_threads(run["torch_threads"])
    env = HintEnv(settings, scenarios, config=environment)
    if ppo["n_envs"] > 1:
        from stable_baselines3.common.vec_env import DummyVecEnv
        env = DummyVecEnv([lambda: HintEnv(settings, scenarios, config=environment)
                           for _ in range(ppo["n_envs"])])
    validation = config["validation"]
    panel = HintEnv(settings, scenarios, "validation",
                    replace(environment, steps_per_object=validation["steps_per_object"]))
    ids = tuple(panel.scenarios)[:validation["scenario_limit"] or None]
    cases = [(case, case_seed, guided) for case in ids for case_seed in validation["seeds"]
             for guided in validation["guided"]]
    if not cases:
        raise ValueError("The validation panel is empty")
    latest, best = path / "latest.zip", path / "best.zip"
    progress_file = path / "progress.json"
    saved = read_json(progress_file) if progress_file.exists() else {"validations": [], "segments": [], "status": "running"}
    args = {k: v for k, v in ppo.items() if k not in ("n_envs", "device", "layers")}
    model = PPO.load(latest, env=env, device=ppo["device"]) if latest.exists() else PPO(
        "MlpPolicy", env, **args, device=ppo["device"], seed=seed, policy_kwargs={"net_arch": ppo["layers"]})
    if model.num_timesteps > steps:
        raise ValueError("Checkpoint exceeds the configured training budget")
    best_score = max((r["score"] for r in saved["validations"]), default=-1.0)
    saved["status"] = "running"
    writer = SummaryWriter(log_dir=str(path / "tensorboard"))
    try:
        while True:
            step = model.num_timesteps
            last = saved["validations"][-1]["step"] if saved["validations"] else 0
            if step > last and (step % interval == 0 or step == steps):
                metrics = validate(model, panel, cases, deadline)
                if metrics["score"] > best_score:
                    save_model(best, model)
                    best_score = metrics["score"]
                    saved["best_step"] = step
                saved["validations"].append({"step": step, **metrics})
                write_json(progress_file, saved)
                for key, value in metrics.items():
                    if key != "episodes":
                        writer.add_scalar(f"validation/{key}", value, step)
                writer.flush()
                print(f"{path.name}: {step}/{steps} steps, validation {metrics['score']:.2f}", flush=True)
                if on_validation is not None:
                    on_validation(step, metrics)
            if step == steps:
                break
            if deadline is not None and monotonic() >= deadline:
                raise TimeoutError("Training budget exhausted")
            # Publish a recovery checkpoint after each completed PPO update.
            start = perf_counter()
            callback = Progress(deadline)
            model.learn(total_timesteps=rollout_steps, callback=callback, reset_num_timesteps=False)
            if model.num_timesteps != step + rollout_steps or (deadline is not None and monotonic() >= deadline):
                raise TimeoutError("Training budget exhausted")
            save_model(latest, model)
            append_json(path / "episodes.jsonl", callback.episodes)
            training_metrics = {k: float(v) for k, v in model.logger.name_to_value.items()
                                if k.startswith("train/") and isinstance(v, (float, int))}
            saved["segments"].append({"steps": rollout_steps, "step": model.num_timesteps,
                                      "seconds": perf_counter() - start, "metrics": training_metrics})
            write_json(progress_file, saved)
            for key, value in training_metrics.items():
                writer.add_scalar(key, value, model.num_timesteps)
            for episode in callback.episodes:
                for key in ("score", "improvement", "critical_score", "functional_score"):
                    writer.add_scalar(f"episode/{key}", episode[key], episode["step"])
            writer.flush()
        saved["status"] = "completed"
    except (KeyboardInterrupt, TimeoutError):
        saved["status"] = "interrupted"
        raise
    except Exception:
        saved["status"] = "failed"
        raise
    finally:
        writer.close()
        write_json(progress_file, saved)
        env.close()
        panel.close()
    return next(r for r in saved["validations"] if r["step"] == saved["best_step"])


def benchmark(path, settings, scenarios, config):
    from .environment import initialize, score
    import numpy as np

    started = perf_counter()
    train_cases = [s for s in scenarios if s["split"] == "train"]
    rng = np.random.default_rng(config["training"]["seed"])
    count = config["benchmark"]["evaluations"]
    for i in range(count):
        prepared = next(iter(train_cases[i % len(train_cases)]["choices"].values()))
        score(prepared, initialize(prepared, settings, rng, bool(i % 2)), settings)
    seconds = perf_counter() - started
    path.mkdir(parents=True, exist_ok=True)
    write_json(path / "benchmark.json", {"evaluations": count, "evaluator_seconds": seconds,
                                         "evaluations_per_second": count / seconds})
    train(path / "benchmark-training", settings, scenarios, config, steps=config["benchmark"]["steps"])
    progress = read_json(path / "benchmark-training" / "progress.json")
    train_seconds = sum(segment["seconds"] for segment in progress["segments"])
    training_bytes = sum(file.stat().st_size for file in (path / "benchmark-training").rglob("*") if file.is_file())
    result = {**read_json(path / "benchmark.json"),
              "training_steps_per_second": config["benchmark"]["steps"] / train_seconds,
              "training_seconds": train_seconds, "training_bytes": training_bytes}
    write_json(path / "benchmark.json", result)
