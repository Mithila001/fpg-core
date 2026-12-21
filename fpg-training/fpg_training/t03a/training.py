
"""PPO training and deterministic validation. Neither uses the solver."""

from dataclasses import asdict, replace
from math import ceil
from pathlib import Path
from statistics import fmean, pstdev
from time import monotonic, perf_counter, sleep
import json
import os

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
import numpy as np
import torch
from torch.utils.tensorboard import SummaryWriter

from .environment import EnvConfig, HintEnv, summarize_behavior

VALIDATION_KEYS = ("score", "critical_score", "functional_score", "improvement")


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


def rollout(model, env, *, scenario_id, seed, guided, count=None, deadline=None, greedy=False):
    obs, _ = env.reset(seed=seed, options={"scenario_id": scenario_id, "guided": guided,
                                          "hallway_count": count})
    done = False
    rng = np.random.default_rng([seed, 1]) if model is None else None
    while not done:
        if deadline is not None and monotonic() >= deadline:
            raise TimeoutError("Rollout budget exhausted")
        action = rng.uniform(-1, 1, size=6) if rng is not None else model.predict(obs, deterministic=True)[0]
        obs, _, done, _, info = env.step(action, greedy=greedy)
    return info


def validate(model, env, cases, deadline):
    started = perf_counter()
    rows = [rollout(model, env, scenario_id=case, seed=seed, guided=guided, deadline=deadline)
            for case, seed, guided in cases]
    metrics = {key: fmean(row[key] for row in rows)
               for key in VALIDATION_KEYS}
    return {**metrics, "initial_score": fmean(row["initial_score"] for row in rows),
            "score_std": pstdev(row["score"] for row in rows),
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


def new_model(env, ppo, seed):
    args = {k: v for k, v in ppo.items() if k not in ("n_envs", "device", "layers")}
    return PPO("MlpPolicy", env, **args, device=ppo["device"],
               seed=seed, policy_kwargs={"net_arch": ppo["layers"]})


def record_learning(writer, episodes, step, seconds, steps):
    writer.add_scalar("performance/steps_per_second", steps / seconds, step)
    if episodes:
        behavior = summarize_behavior(episodes)
        for tag, key in (("mean_episode_reward", "episode_reward"), ("mean_best_score", "score"),
                         ("mean_improvement", "improvement")):
            writer.add_scalar(f"learning/{tag}", fmean(row[key] for row in episodes), step)
        for key in ("changed_pct", "improving_pct"):
            writer.add_scalar(f"behavior/{key}", behavior[key], step)
        writer.add_scalar("behavior/episodes_improved_pct", 100 - behavior["retained_initial_pct"], step)


def train(path: Path, settings, scenarios, config, *, steps=None, seed=None, deadline=None,
          on_validation=None, focused_logs=None, panel_scenarios=None):
    ppo = config["ppo"]
    run = config["training"]
    environment = EnvConfig(**config["environment"])
    steps = run["steps"] if steps is None else steps
    seed = run["seed"] if seed is None else seed
    interval = run["validation_every"]
    rollout_steps = ppo["n_steps"] * ppo["n_envs"]
    focused = focused_logs is not None
    requested = steps
    if focused:
        steps = ceil(steps / rollout_steps) * rollout_steps
    if (steps < rollout_steps or interval < rollout_steps or steps % rollout_steps
            or interval % rollout_steps or ppo["batch_size"] <= 1
            or rollout_steps % ppo["batch_size"]):
        raise ValueError("Training and validation budgets must align with rollouts, and batches must divide rollouts")
    path.mkdir(parents=True, exist_ok=True)
    spec = {"seed": seed, "steps": steps, "ppo": ppo, "environment": asdict(environment),
            "validation": config["validation"], "validation_every": interval}
    if focused:
        spec["requested_steps"] = requested
        spec["tensorboard_detailed"] = run.get("tensorboard_detailed", False)
    freeze(path / "training.json", spec)
    torch.set_num_threads(run["torch_threads"])
    env = HintEnv(settings, scenarios, config=environment, diagnostics=focused)
    if ppo["n_envs"] > 1:
        from stable_baselines3.common.vec_env import DummyVecEnv
        env = DummyVecEnv([lambda: HintEnv(settings, scenarios, config=environment, diagnostics=focused)
                           for _ in range(ppo["n_envs"])])
    validation = config["validation"]
    panel = HintEnv(settings, scenarios if panel_scenarios is None else panel_scenarios, "validation",
                    replace(environment, steps_per_object=validation["steps_per_object"]), diagnostics=focused)
    ids = tuple(panel.scenarios)[:validation["scenario_limit"] or None]
    cases = [(case, case_seed, guided) for case in ids for case_seed in validation["seeds"]
             for guided in validation["guided"]]
    if not cases:
        raise ValueError("The validation panel is empty")
    latest, best = path / "latest.zip", path / "best.zip"
    progress_file = path / "progress.json"
    saved = read_json(progress_file) if progress_file.exists() else {"validations": [], "segments": [], "status": "running"}
    model = PPO.load(latest, env=env, device=ppo["device"]) if latest.exists() else new_model(env, ppo, seed)
    if model.num_timesteps > steps:
        raise ValueError("Checkpoint exceeds the configured training budget")
    best_score = max((r["score"] for r in saved["validations"]), default=-1.0)
    saved["status"] = "running"
    writer = SummaryWriter(log_dir=str(focused_logs if focused else path / "tensorboard"))
    detail = not focused or run.get("tensorboard_detailed", False)
    if focused:
        saved["executed_steps"] = model.num_timesteps
    try:
        while True:
            step = model.num_timesteps
            last = saved["validations"][-1]["step"] if saved["validations"] else -int(focused)
            if step > last and (step % interval == 0 or step == steps):
                if focused:
                    print(f"Validating {len(cases)} episodes at {step}/{steps} steps", flush=True)
                metrics = validate(model, panel, cases, deadline)
                if metrics["score"] > best_score:
                    save_model(best, model)
                    best_score = metrics["score"]
                    saved["best_step"] = step
                saved["validations"].append({"step": step, **metrics})
                write_json(progress_file, saved)
                if focused:
                    for tag, key in (("mean_best_score", "score"), ("mean_critical_score", "critical_score"),
                                     ("mean_functional_score", "functional_score"), ("mean_improvement", "improvement")):
                        writer.add_scalar(f"validation/{tag}", metrics[key], step)
                    writer.add_scalar("validation/best_score_so_far", best_score, step)
                if detail:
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
            elapsed = perf_counter() - start
            saved["segments"].append({"steps": rollout_steps, "step": model.num_timesteps,
                                      "seconds": elapsed, "metrics": training_metrics})
            if focused:
                saved["executed_steps"] = model.num_timesteps
            write_json(progress_file, saved)
            if focused:
                record_learning(writer, callback.episodes, model.num_timesteps, elapsed, rollout_steps)
            if detail:
                for key, value in training_metrics.items():
                    writer.add_scalar(key, value, model.num_timesteps)
                for episode in callback.episodes:
                    for key in VALIDATION_KEYS:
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
