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


@pytest.mark.parametrize("version,split", [(1, "held_out"), (2, "validation"), (2, "test")])
def test_matched_evaluation_and_selection(monkeypatch, tmp_path, version, split):
    run = tmp_path / "run"
    checkpoint = run / "checkpoints/step-000000000006"
    checkpoint.mkdir(parents=True)
    (checkpoint / "model.zip").write_bytes(b"model")
    catalogue = {"scenarios": [{"id": "floor", "split": split}], "room_ids": ["room"],
                 "profile": {}, "config": {"solver": {}}, "versions": {}}
    if split == "test":
        catalogue["scenarios"].extend([{"id": "train", "split": "train"},
                                       {"id": "validation", "split": "validation"}])
    metadata = {"step": 6}
    run_metadata = {"room_ids": ["room"], "normalization": {"axis": 10}, "device": "cpu"}
    decoder = "zone-3x3-v1"
    if version == 2:
        catalogue.update(version=2, action_decoder_version=decoder, normalization={"axis": 10})
        run_metadata["action_decoder_version"] = decoder
        metadata.update(action_decoder_version=decoder, sha256={"model.zip": evaluate.file_hash(checkpoint / "model.zip")})
        original_step = FakeEnv.step

        def step(self, action):
            obs, reward, terminated, truncated, info = original_step(self, action)
            return obs, reward, terminated, truncated, dict(info, action_decoder_version=decoder, hints={})

        monkeypatch.setattr(FakeEnv, "step", step)
    (run / "catalogue.json").write_text(json.dumps(catalogue), encoding="utf-8")
    if version == 2:
        metadata["catalogue_sha256"] = evaluate.file_hash(run / "catalogue.json")
    (checkpoint / "checkpoint.json").write_text(json.dumps(metadata), encoding="utf-8")
    (run / "run.json").write_text(json.dumps(run_metadata), encoding="utf-8")
    calls = []
    def baseline(cat, row, seed, strategy):
        calls.append((row["id"], seed, strategy))
        record = {"scenario_id": row["id"], "split": row["split"], "seed": seed, "strategy": strategy,
                "solver_status": "unknown", "attempt_count": 1, "first_feasible_seconds": None, "passed_critical": None,
                "total_score": None, "error": None, "evaluation_error": None, "opening_error": None,
                "elapsed_seconds": .01}
        if version == 2:
            record["action_decoder_version"] = decoder
        return record
    monkeypatch.setattr(evaluate, "FloorPlanEnv", FakeEnv)
    monkeypatch.setattr(evaluate.SAC, "load", lambda *a, **k: FakeModel())
    monkeypatch.setattr(evaluate, "run_case", baseline)
    output = tmp_path / "evaluation"
    monkeypatch.setattr(sys, "argv", ["evaluate", "run", "--run", str(run), "--checkpoint", str(checkpoint),
                                      "--output", str(output), "--seeds", "41", "42"] + (["--split", "test"] if split == "test" else []))
    evaluate.main()
    records = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    strategies = {"none", "random", "grid"} | ({"zone_random"} if version == 2 else set())
    assert len(records) == 2 * (len(strategies) + 1) and len(calls) == 2 * len(strategies)
    assert {(r["seed"], r["strategy"]) for r in records} == {(s, t) for s in (41, 42) for t in strategies | {"policy"}}
    assert {r["scenario_id"] for r in records} == {"floor"}
    assert json.loads((output / "evaluation.json").read_text())["split"] == split
    summary = json.loads((output / "summary.json").read_text())
    assert summary["policy"]["feasible"] == 2 and summary["policy"]["critical_pass"] == 2
    monkeypatch.setattr(evaluate, "run_case", lambda *args: pytest.fail("baseline was rerun"))
    reused = tmp_path / "reused"
    monkeypatch.setattr(sys, "argv", ["evaluate", "run", "--run", str(run), "--checkpoint", str(checkpoint),
                                      "--output", str(reused), "--seeds", "41", "42", "--baseline", str(output), "--split", split])
    evaluate.main()
    assert json.loads((reused / "summary.json").read_text())["none"]["cases"] == 2
    baseline_catalogue = json.loads((output / "catalogue.json").read_text())
    if version == 2:
        baseline_catalogue.pop("action_decoder_version")
    else:
        baseline_catalogue["profile"] = {"changed": True}
    (output / "catalogue.json").write_text(json.dumps(baseline_catalogue), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evaluate", "run", "--run", str(run), "--checkpoint", str(checkpoint),
                                      "--output", str(tmp_path / "mismatch"), "--seeds", "41", "42", "--baseline", str(output), "--split", split])
    with pytest.raises(ValueError, match="differ"):
        evaluate.main()
    choice = tmp_path / "best.json"
    monkeypatch.setattr(sys, "argv", ["evaluate", "select-best", "--run", str(run), "--evaluations", str(output), "--output", str(choice)])
    if split == "test":
        with pytest.raises(ValueError, match="requires all frozen validation"):
            evaluate.main()
        assert not choice.exists()
        return
    evaluate.main()
    selected = json.loads(choice.read_text())
    assert selected["policy_summary"]["critical_pass"] == 2
    assert selected["selection_order"] == ["critical_pass_rate", "mean_valid_score", "feasibility_rate", "first_feasible_median_seconds"]
    with pytest.raises(FileExistsError):
        evaluate.main()


def test_policy_evaluation_preserves_explicit_solver_seed():
    env = FakeEnv({"scenarios": [{"id": "floor", "split": "held_out"}]}, "held_out")
    record = evaluate.evaluate_case(env, FakeModel(), env.scenarios[0], 42)
    assert env.seen == [(42, {"scenario_id": "floor", "solver_seed": 42})]
    assert record["seed"] == 42 and record["strategy"] == "policy"


def test_checkpoint_references_survive_migration(tmp_path):
    target = (tmp_path / "checkpoints/step-000000000006").resolve()
    assert evaluate.checkpoint_in_run(tmp_path, "checkpoints/step-000000000006") == target
    assert evaluate.checkpoint_in_run(tmp_path, r"F:\old\checkpoints\step-000000000006") == target
    with pytest.raises(ValueError):
        evaluate.checkpoint_in_run(tmp_path, "../unrelated")


def test_batch_reuses_first_evaluation_for_later_checkpoints(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(evaluate.subprocess, "run", lambda command, check: commands.append(command))
    root = tmp_path / "batch"
    monkeypatch.setattr(sys, "argv", ["evaluate", "batch", "--run", str(tmp_path / "run"),
                                      "--checkpoints", "step-0001", "step-0002", "--output", str(root), "--split", "test"])
    evaluate.main()
    assert all(command[command.index("--split") + 1] == "test" for command in commands)
    assert "--baseline" not in commands[0]
    assert commands[1][-2:] == ["--baseline", str(root / "step-0001")]


def test_ranking_uses_all_attempts_and_requested_priority():
    def summary(cases, passed, quality, feasible, timing):
        return {"cases": cases, "critical_pass": passed, "mean_valid_score": quality,
                "feasible": feasible, "first_feasible_median_seconds": timing}

    # A perfect conditional pass rate among feasible results is still 1/4 overall.
    assert evaluate.rank(summary(4, 2, 70, 2, 10)) > evaluate.rank(summary(4, 1, 100, 4, 1))
    assert evaluate.rank(summary(4, 2, 80, 2, 10)) > evaluate.rank(summary(4, 2, 79, 4, 1))
    assert evaluate.rank(summary(4, 2, 80, 3, 10)) > evaluate.rank(summary(4, 2, 80, 2, 1))
    assert evaluate.rank(summary(4, 2, 80, 3, 3)) > evaluate.rank(summary(4, 2, 80, 3, 4))
    assert evaluate.rank(summary(8, 2, 100, 2, 1)) < evaluate.rank(summary(4, 2, 60, 4, 10))
    assert evaluate.rank(summary(4, 0, None, 0, None)) < evaluate.rank(summary(4, 1, 1, 1, 100))
    with pytest.raises(ValueError, match="no attempts"):
        evaluate.rank(summary(0, 0, None, 0, None))
