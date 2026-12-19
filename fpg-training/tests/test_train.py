import json
import sys

import gymnasium as gym
import numpy as np
import pytest
import torch
from fpg_training import preflight, train, validation
from gymnasium import spaces
from stable_baselines3 import SAC


class SmallEnv(gym.Env):
    def __init__(self, catalogue, split="train"):
        self.catalogue = catalogue
        self.room_ids = ("room",)
        self.normalization = {"axis": 10, "area": 100, "aspect": 1}
        self.observation_space = spaces.Box(0, 1, shape=(2,), dtype=np.float32)
        self.action_space = spaces.Box(-1, 1, shape=(2,), dtype=np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        return np.array([0.2, 0.4], dtype=np.float32), {}

    def step(self, action):
        info = {"scenario_id": "test", "solver_status": "feasible", "passed_critical": True,
                "first_feasible_seconds": 1.0, "total_score": 90.0,
                "reward_components": {"base": 2.0, "quality": .81, "speed": .04}}
        return np.array([0.2, 0.4], dtype=np.float32), 2.85, True, False, info


class StatefulEnv(SmallEnv):
    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        value = float(self.np_random.random())
        self.snapshot, self.scenario, self.episode_seed = {"value": value}, {"id": str(value)}, 42
        return np.array([value, 0.4], dtype=np.float32), {}

    def step(self, action):
        assert self.snapshot is not None
        obs, reward, terminated, truncated, info = super().step(action)
        info["scenario_id"] = self.scenario["id"]
        self.snapshot = None
        return obs, reward, terminated, truncated, info


def test_train_saves_and_resumes_model_and_replay(monkeypatch, tmp_path):
    catalogue = {"config": {"training": {"algorithm": "SAC", "policy": "MlpPolicy", "num_envs": 1,
                 "gamma": 0, "seed": 42, "device": "cpu"},
                 "solver": {"initial_time_limit": 20}, "output": {"tensorboard_enabled": True}}}
    source = tmp_path / "catalogue.json"
    source.write_text(json.dumps(catalogue), encoding="utf-8")
    output = tmp_path / "run"
    monkeypatch.setattr(train, "FloorPlanEnv", SmallEnv)
    monkeypatch.setattr(sys, "argv", ["train", "start", "--catalogue", str(source), "--output", str(output),
                                      "--steps", "3", "--checkpoint-every", "3", "--learning-starts", "1",
                                      "--batch-size", "2", "--buffer-size", "16"])
    train.main()
    first = output / "checkpoints/step-000000000003"
    assert (first / "model.zip").exists() and (first / "replay_buffer.pkl").exists()
    assert (first / "random_state.pkl").exists()
    assert set(json.loads((first / "checkpoint.json").read_text())["sha256"]) == {
        "model.zip", "replay_buffer.pkl", "random_state.pkl"}
    model = SAC.load(first / "model.zip")
    model.load_replay_buffer(first / "replay_buffer.pkl")
    assert model.num_timesteps == 3 and model._n_updates > 0 and model.replay_buffer.size() == 3
    monkeypatch.setattr(preflight, "FloorPlanEnv", SmallEnv)
    assert preflight.inspect(output)["integrity"] == "verified"
    assert list((output / "tensorboard").rglob("events.out.tfevents.*"))
    (output / "checkpoints/step-000000000004.partial").mkdir()
    monkeypatch.setattr(sys, "argv", ["train", "resume", "--run", str(output),
                                      "--steps", "2", "--checkpoint-every", "2"])
    train.main()
    second = output / "checkpoints/step-000000000005"
    resumed = SAC.load(second / "model.zip")
    resumed.load_replay_buffer(second / "replay_buffer.pkl")
    assert resumed.num_timesteps == 5 and resumed.replay_buffer.size() == 5
    assert resumed._n_updates > model._n_updates
    records = [json.loads(line) for line in (output / "episodes.jsonl").read_text().splitlines()]
    assert [x["step"] for x in records] == [1, 2, 3, 4, 5]
    assert records[0]["segment"] != records[-1]["segment"]
    monkeypatch.setattr(sys, "argv", ["train", "resume", "--run", str(output), "--checkpoint", str(first),
                                      "--steps", "1"])
    with pytest.raises(ValueError, match="latest completed"):
        train.main()
    (second / "replay_buffer.pkl").write_bytes(b"corrupt")
    monkeypatch.setattr(sys, "argv", ["train", "resume", "--run", str(output), "--checkpoint", str(second),
                                      "--steps", "1"])
    with pytest.raises(ValueError, match="hash mismatch"):
        train.main()
    with pytest.raises(ValueError, match="hash mismatch"):
        preflight.inspect(output)


def test_resume_restores_pending_environment_and_random_state(monkeypatch, tmp_path):
    catalogue = {"config": {"training": {"algorithm": "SAC", "policy": "MlpPolicy", "num_envs": 1,
                 "gamma": 0, "seed": 42, "device": "cpu"},
                 "solver": {"initial_time_limit": 20}, "output": {"tensorboard_enabled": False}}}
    source = tmp_path / "catalogue.json"
    source.write_text(json.dumps(catalogue), encoding="utf-8")
    monkeypatch.setattr(train, "FloorPlanEnv", StatefulEnv)
    for name, steps in (("continuous", "4"), ("resumed", "2")):
        monkeypatch.setattr(sys, "argv", ["train", "start", "--catalogue", str(source), "--output", str(tmp_path / name),
                                          "--steps", steps, "--checkpoint-every", "2", "--learning-starts", "1",
                                          "--batch-size", "2", "--buffer-size", "16"])
        train.main()
    run = tmp_path / "resumed"
    monkeypatch.setattr(sys, "argv", ["train", "resume", "--run", str(run), "--checkpoint",
                                      str(run / "checkpoints/step-000000000002"), "--steps", "2", "--checkpoint-every", "2"])
    train.main()
    continuous = SAC.load(tmp_path / "continuous/checkpoints/step-000000000004/model.zip")
    resumed = SAC.load(run / "checkpoints/step-000000000004/model.zip")
    for key, value in continuous.policy.state_dict().items():
        assert torch.equal(value, resumed.policy.state_dict()[key])


@pytest.mark.parametrize("steps_option, expected_steps", [([], 3000), (["--steps", "1"], 1)])
def test_catalogue_training_defaults_and_cli_override(monkeypatch, tmp_path, steps_option, expected_steps):
    catalogue = {"config": {"training": {"algorithm": "SAC", "policy": "MlpPolicy", "num_envs": 1,
                 "gamma": 0, "seed": 42, "device": "cpu", "learning_starts": 3,
                 "batch_size": 4, "buffer_size": 20, "checkpoint_every": 7, "episodes": 3000},
                 "solver": {"initial_time_limit": 20}, "output": {"tensorboard_enabled": False}}}
    source = tmp_path / "catalogue.json"
    source.write_text(json.dumps(catalogue), encoding="utf-8")
    monkeypatch.setattr(train, "FloorPlanEnv", SmallEnv)
    seen = []
    monkeypatch.setattr(train, "train", lambda model, run, steps, interval: seen.append((model, steps, interval)))
    monkeypatch.setattr(sys, "argv", ["train", "start", "--catalogue", str(source), "--output", str(tmp_path / "run"),
                                      "--batch-size", "2", *steps_option])
    train.main()
    model, steps, interval = seen[0]
    assert steps == expected_steps
    assert (model.learning_starts, model.batch_size, model.buffer_size, interval) == (3, 2, 20, 7)


def test_v2_validation_resume_and_earlier_tie(monkeypatch, tmp_path):
    import subprocess
    import tomllib
    from pathlib import Path

    config = tomllib.loads((Path(__file__).resolve().parents[1] / "configs/v2.toml").read_text())
    config["output"]["tensorboard_enabled"] = False
    config["training"].update(validation_every=2, validation_seeds=[42], checkpoint_every=3,
                              learning_starts=1, batch_size=2, buffer_size=16)
    decoder = "zone-3x3-v1"
    row = {"id": "validation-floor", "split": "validation"}
    catalogue = {"version": 2, "action_decoder_version": decoder, "scenarios": [row], "config": config}
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps(catalogue))
    output = tmp_path / "run"

    class ValidationEnv(SmallEnv):
        scenarios = [row]

    monkeypatch.setattr(train, "FloorPlanEnv", SmallEnv)
    monkeypatch.setattr(validation, "FloorPlanEnv", ValidationEnv)
    commands, calls = [], []
    original_run = subprocess.run

    def run(command, **kwargs):
        if "fpg_training.validation" not in command:
            return original_run(command, **kwargs)
        commands.append(int(command[-1]))
        validation.validate_checkpoint(output, commands[-1])

    def evaluate_case(env, model, row, seed):
        assert seed == 42 and row["split"] == "validation"
        calls.append(model.num_timesteps)
        if len(calls) == 1:
            raise RuntimeError("interrupted validation")
        return {"scenario_id": row["id"], "seed": seed, "strategy": "policy", "split": "validation",
                "action_decoder_version": decoder, "attempt_count": 1, "solver_status": "feasible",
                "first_feasible_seconds": 1.0, "evaluation_status": "completed", "passed_critical": True,
                "total_score": 90.0, "elapsed_seconds": 1.0, "error": None, "evaluation_error": None, "opening_error": None}

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(validation, "evaluate_case", evaluate_case)
    monkeypatch.setattr(sys, "argv", ["train", "start", "--catalogue", str(path), "--output", str(output), "--steps", "4"])
    with pytest.raises(RuntimeError, match="interrupted validation"):
        train.main()
    assert list((output / "validation").glob("*.partial"))
    assert not (output / "best.json").exists()
    monkeypatch.setattr(sys, "argv", ["train", "resume", "--run", str(output), "--steps", "2"])
    train.main()
    assert commands == calls == [2, 2, 4]
    best = json.loads((output / "best.json").read_text())
    assert best["step"] == 2 and best["policy_summary"]["critical_pass"] == 1
    assert best["model_sha256"] == train.file_hash(output / best["checkpoint"] / "model.zip")
    latest = output / "checkpoints/step-000000000004"
    assert json.loads((latest / "checkpoint.json").read_text())["gradient_updates"] == 12
    validation.validate_checkpoint(output, 4)
    assert calls == [2, 2, 4]
