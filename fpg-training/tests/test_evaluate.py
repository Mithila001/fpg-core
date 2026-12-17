import json
import sys

import numpy as np
import pytest
from fpg_training import evaluate


class FakeEnv:
    def __init__(self, catalogue, split):
        self.scenarios = [r for r in catalogue["scenarios"] if r["split"] == split]
        self.room_ids = ("room",)
        self.normalization = {"axis": 10}
        self.observation_space = "obs"
        self.action_space = "action"
        self.seen = []

    def reset(self, *, seed, options):
        self.seen.append((seed, options))
        return np.array([0], dtype=np.float32), {}

    def step(self, action):
        return None, 2.5, True, False, {"solver_status": "feasible", "attempt_count": 1,
                "solver_duration_ms": 100, "first_feasible_seconds": 0.05, "evaluation_status": "completed",
                "passed_critical": True, "total_score": 80}

    def close(self):
        pass


class FakeModel:
    num_timesteps = 6
    observation_space = "obs"
    action_space = "action"

    def predict(self, obs, deterministic):
        assert deterministic
        return np.zeros(2), None


def test_matched_evaluation_and_selection(monkeypatch, tmp_path):
    run = tmp_path / "run"
    checkpoint = run / "checkpoints/step-000000000006"
    checkpoint.mkdir(parents=True)
    (checkpoint / "model.zip").write_bytes(b"model")
    (checkpoint / "checkpoint.json").write_text(json.dumps({"step": 6}), encoding="utf-8")
    catalogue = {"scenarios": [{"id": "floor", "split": "held_out"}], "room_ids": ["room"]}
    (run / "catalogue.json").write_text(json.dumps(catalogue), encoding="utf-8")
    (run / "run.json").write_text(json.dumps({"room_ids": ["room"], "normalization": {"axis": 10}, "device": "cpu"}), encoding="utf-8")
    calls = []
    def baseline(cat, row, seed, strategy):
        calls.append((row["id"], seed, strategy))
        return {"scenario_id": row["id"], "split": row["split"], "seed": seed, "strategy": strategy,
                "solver_status": "unknown", "first_feasible_seconds": None, "passed_critical": None,
                "total_score": None, "error": None, "evaluation_error": None, "opening_error": None,
                "elapsed_seconds": .01}
    monkeypatch.setattr(evaluate, "FloorPlanEnv", FakeEnv)
    monkeypatch.setattr(evaluate.SAC, "load", lambda *a, **k: FakeModel())
    monkeypatch.setattr(evaluate, "run_case", baseline)
    output = tmp_path / "evaluation"
    monkeypatch.setattr(sys, "argv", ["evaluate", "run", "--run", str(run), "--checkpoint", str(checkpoint),
                                      "--output", str(output), "--seeds", "41", "42"])
    evaluate.main()
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len(records) == 8 and len(calls) == 6
    assert {(r["seed"], r["strategy"]) for r in records} == {(s, t) for s in (41, 42) for t in ("none", "random", "grid", "policy")}
    summary = json.loads((output / "summary.json").read_text())
    assert summary["policy"]["feasible"] == 2 and summary["policy"]["critical_pass"] == 2
    choice = tmp_path / "best.json"
    monkeypatch.setattr(sys, "argv", ["evaluate", "select-best", "--run", str(run), "--evaluations", str(output), "--output", str(choice)])
    evaluate.main()
    assert json.loads(choice.read_text())["policy_summary"]["critical_pass"] == 2
    with pytest.raises(FileExistsError):
        evaluate.main()


def test_policy_evaluation_preserves_explicit_solver_seed():
    env = FakeEnv({"scenarios": [{"id": "floor", "split": "held_out"}]}, "held_out")
    record = evaluate.evaluate_case(env, FakeModel(), env.scenarios[0], 42)
    assert env.seen == [(42, {"scenario_id": "floor", "solver_seed": 42})]
    assert record["seed"] == 42 and record["strategy"] == "policy"
