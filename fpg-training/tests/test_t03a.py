
import ast
import csv
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import pytest

from fpg_training.t03a import pipeline
from fpg_training.t03a.catalogue import build_catalogue
from fpg_training.t03a.environment import EnvConfig, HintEnv
from fpg_training.t03a.geometry import eligible_hallway_lengths
from fpg_training.t03a.settings import read_settings


@pytest.fixture(scope="module")
def catalogue():
    return build_catalogue()


def test_catalogue(catalogue):
    settings, scenarios = catalogue
    assert settings["hallway_count"] == {"min": 1, "max": 4}
    assert [sum(s["split"] == split for s in scenarios) for split in ("train", "validation", "test")] == [180, 30, 30]
    assert len({s["id"] for s in scenarios}) == len(scenarios)
    assert len({s["family"] for s in scenarios}) == 16
    for family in {s["family"] for s in scenarios}:
        rows = [s for s in scenarios if s["family"] == family]
        assert len({s["split"] for s in rows}) == 1
        assert {s["condition"] for s in rows} == {"compact", "moderate", "spacious"}
        assert len({tuple((p.floor.width, p.floor.length) for p in s["choices"].values()) for s in rows}) == 15
        assert all(tuple(s["choices"]) == (1, 2, 3, 4) for s in rows)
        assert all(p.size == "medium" for s in rows for p in s["choices"].values())


def test_environment(catalogue, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Training called the actual solver")
    monkeypatch.setattr(pipeline, "generate_floor_plan", forbidden)
    settings, scenarios = catalogue
    env = HintEnv(settings, scenarios, config=EnvConfig(steps_per_object=1, quality_coefficient=1.5))
    obs, info = env.reset(seed=42)
    assert env.observation_space.contains(obs)
    first = np.ones(6, dtype=np.float32)
    obs, reward, done, cut, _ = env.step(first)
    assert not (done or cut)
    assert reward == 0 and env.count == 4
    assert env.observation_space.contains(obs)
    assert env.current["score"] == pytest.approx(.6 * env.current["critical_score"] + .4 * env.current["functional_score"])
    initial = env.current["score"]
    starting_areas = {r["room_id"]: r["nominal_area"] for r in env.current["footprints"] if r["room_type"] != "hallway"}
    initial_points = [p.copy() for p in env.points]
    total_reward = 0
    for step in range(env.budget):
        before = [p.copy() for p in env.points]
        previous = env.current["score"]
        action = np.ones(6, dtype=np.float32)
        action[4:] = -1 if step % 2 else 1
        obs, reward, done, cut, summary = env.step(action)
        assert env.observation_space.contains(obs)
        assert not cut and done == (step == env.budget - 1)
        assert before[:-1] == env.points[:-1]
        last = env.points[-1]
        assert 0 <= last["x"] <= env.prepared.floor.width
        assert 0 <= last["y"] <= env.prepared.floor.length
        distance = math.hypot(last["x"] - before[-1]["x"], last["y"] - before[-1]["y"])
        assert distance <= .1 * min(env.prepared.floor.width, env.prepared.floor.length) + 1e-9
        assert last["length"] in eligible_hallway_lengths(env.prepared.rooms[-1], "medium", settings)
        assert starting_areas == {r["room_id"]: r["nominal_area"] for r in env.current["footprints"]
                                  if r["room_type"] != "hallway"}
        expected = (env.current["score"] - previous) / 100
        assert reward == pytest.approx(expected + (1.5 * env.best["score"] / 100 if done else 0))
        total_reward += reward
    assert env.best["score"] >= initial
    assert total_reward == pytest.approx((env.current["score"] - initial + 1.5 * env.best["score"]) / 100)
    assert summary["adjustments"] == env.budget
    _, repeated = env.reset(seed=42)
    assert repeated == info
    env.step(first)
    assert env.points == initial_points


def test_no_lab_imports():
    for file in Path(pipeline.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("fpg_lab")
            if isinstance(node, ast.Import):
                assert not any(alias.name.startswith("fpg_lab") for alias in node.names)
    assert sum(w[0] for w in read_settings()["weights"].values()) == 60


def test_v2_workflow(catalogue, monkeypatch, tmp_path):
    from stable_baselines3 import PPO
    from stable_baselines3.common.logger import configure
    from tensorboard.backend.event_processing.event_multiplexer import EventMultiplexer

    from fpg_training.t03a import __main__ as cli
    from fpg_training.t03a.catalogue import scenario_panel
    from fpg_training.t03a.training import read_json, rollout

    settings, scenarios = catalogue
    panel = scenario_panel(scenarios, "validation", 16)
    assert panel == scenario_panel(scenarios, "validation", 16)
    assert len({s["family"] for s in panel}) == 2
    assert len({s["request"]["aspect_ratio"] for s in panel}) == 5
    assert len({s["condition"] for s in panel}) == 3
    assert all(s["split"] == "validation" for s in panel)
    monkeypatch.setattr(cli, "build_catalogue", lambda **_: catalogue)

    def fake_learn(model, *, total_timesteps, callback, reset_num_timesteps):
        assert not reset_num_timesteps
        env = model.get_env().envs[0].unwrapped
        model.num_timesteps += total_timesteps
        model.set_logger(configure(format_strings=[]))
        model.logger.record("train/loss", 1.0)
        callback.episodes.append({"step": model.num_timesteps, **rollout(
            model, env, scenario_id=next(iter(env.scenarios)), seed=42, guided=True,
        )})

    monkeypatch.setattr(PPO, "learn", fake_learn)
    source = Path(__file__).resolve().parents[1] / "configs" / "t03a-v2.toml"
    assert cli.configuration(source)["training"]["steps"] == 100000
    config = tmp_path / "tiny.toml"
    config.write_text(source.read_text(encoding="utf-8")
                      .replace("steps = 100000", "steps = 63").replace("8192", "64").replace("1024", "64")
                      .replace("steps_per_object = 10", "steps_per_object = 1")
                      .replace("[validation]", "[validation]\nsteps_per_object = 1")
                      .replace("scenario_limit = 16", "scenario_limit = 1"), encoding="utf-8")
    out = tmp_path / "run"
    monkeypatch.setattr(sys, "argv", ["t03a", "v2", "--config", str(config), "--output", str(out),
                                      "--trial21-checkpoint", str(tmp_path / "missing.zip")])
    cli.main()

    report = read_json(out / "report.json")
    assert report["status"] == "completed"
    assert report["training"][0]["steps"] == 64
    assert [row["step"] for row in report["validation_progression"]] == [0, 64]
    assert (out / "single" / "latest.zip").is_file()
    assert (out / report["selection"]["checkpoint"]).is_file()
    assert report["refinement"]["previous_trial21"].startswith("skipped:")
    with (out / "refinement.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for initialization in ("fully_random", "zone_guided"):
        for seed in ("42", "43"):
            case = [r for r in rows if (r["initialization"], r["seed"]) == (initialization, seed)]
            assert len(case) == 5
            assert len({r["initial_score"] for r in case}) == 1
            assert len({r["specification_id"] for r in case}) == 1
            assert {r["evaluator_calls"] for r in case if r["strategy"] == "initial"} == {"1"}
            assert len({r["evaluator_calls"] for r in case if r["strategy"] != "initial"}) == 1
            greedy, = (r for r in case if r["strategy"] == "greedy")
            assert greedy["best_score"] == greedy["final_score"]
    behavior = report["training_behavior"]
    assert behavior["episodes"] == 1
    assert sum(behavior[f"{key}_pct"] for key in ("improving", "regressing", "unchanged")) == pytest.approx(100)
    runs = EventMultiplexer().AddRunsFromDirectory(str(out / "tensorboard")).Reload().Runs()
    assert set(runs) == {"v2"}
    assert len(runs["v2"]["scalars"]) == 12
    assert "train/loss" not in runs["v2"]["scalars"]
    with ZipFile(out / "results-summary.zip") as archive:
        assert set(archive.namelist()) == {"report.md", "report.json", "validation-panel.json",
                                         "validation.csv", "refinement.json", "refinement.csv"}
