import json
import shutil
from pathlib import Path

import pytest
from infrastructure.experiment_history import ExperimentHistory
from infrastructure.experiment_preparation import load_prepared_experiment, prepare_experiment
from infrastructure.experiment_runtime import ExperimentConfig, ExperimentSession


@pytest.fixture
def inputs():
    root = Path(__file__).resolve().parents[1]
    return root / "fixtures" / "valid_no_hallway.requirements.json", root / "configuration.default.toml"


def config(tmp_path, requirements, policy, experiment_id="prepared-1"):
    return ExperimentConfig(experiment_id, requirements, policy, max_duration_seconds=60,
                            max_evaluations=3, recording_root=tmp_path / "records")


def copied_inputs(tmp_path, inputs):
    requirements, policy = inputs
    req_copy, policy_copy = tmp_path / requirements.name, tmp_path / policy.name
    shutil.copyfile(requirements, req_copy)
    shutil.copyfile(policy, policy_copy)
    return req_copy, policy_copy


def test_prepare_persists_validated_snapshot_and_history(tmp_path, inputs):
    requirements, policy = copied_inputs(tmp_path, inputs)
    prepared_record = prepare_experiment(config(tmp_path, requirements, policy))
    record_path = tmp_path / "records/prepared-1/experiment.json"
    record = json.loads(record_path.read_text())
    assert prepared_record["status"] == record["status"] == "prepared"
    assert record["elapsed_seconds"] == 0
    assert record["evaluations"] == [] and record["candidate_geometry"] == {}
    assert record["best_candidate"] is None
    assert record["status_summary"]["remaining_evaluations"] == 3
    assert ExperimentHistory(tmp_path / "records").load("prepared-1")["status"] == "prepared"
    with pytest.raises(FileExistsError):
        prepare_experiment(config(tmp_path, requirements, policy))

    requirements.write_text("changed")
    loaded = load_prepared_experiment("prepared-1", tmp_path / "records")
    assert loaded.context.id == record["task_context_id"]


def test_invalid_inputs_and_budget_are_rejected(tmp_path, inputs):
    requirements, policy = copied_inputs(tmp_path, inputs)
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    with pytest.raises(ValueError):
        prepare_experiment(config(tmp_path, bad, policy))
    with pytest.raises(ValueError):
        ExperimentConfig("bad id", requirements, policy)
    with pytest.raises(ValueError):
        ExperimentConfig("bad-budget", requirements, policy, max_evaluations=0)
    assert not (tmp_path / "records/bad-budget").exists()


def test_activation_preserves_identity_and_starts_from_zero(tmp_path, inputs):
    requirements, policy = copied_inputs(tmp_path, inputs)
    prepare_experiment(config(tmp_path, requirements, policy))
    loaded = load_prepared_experiment("prepared-1", tmp_path / "records")
    claim = tmp_path / "records/prepared-1/.execution.lock"
    claim.touch(exist_ok=False)
    session = ExperimentSession.activate_prepared(
        loaded.context, loaded.config, loaded.provenance, loaded.record, claim
    )
    record = json.loads((tmp_path / "records/prepared-1/experiment.json").read_text())
    assert record["status"] == "active"
    assert record["created_at"] == loaded.record["created_at"]
    assert record["execution_started_at"]
    assert record["elapsed_seconds"] >= 0
    session.interrupt()


def test_corrupted_snapshot_is_rejected(tmp_path, inputs):
    requirements, policy = copied_inputs(tmp_path, inputs)
    prepare_experiment(config(tmp_path, requirements, policy))
    snapshot = tmp_path / "records/prepared-1/trusted_inputs/requirements.json"
    snapshot.write_text(snapshot.read_text() + " ")
    with pytest.raises(ValueError, match="integrity"):
        load_prepared_experiment("prepared-1", tmp_path / "records")


def test_persisted_trusted_task_snapshot_must_match_resolved_context(tmp_path, inputs):
    requirements, policy = copied_inputs(tmp_path, inputs)
    prepare_experiment(config(tmp_path, requirements, policy))
    path = tmp_path / "records/prepared-1/experiment.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["trusted_task_snapshot"]["policy"]["profile_id"] = "different-policy"
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        load_prepared_experiment("prepared-1", tmp_path / "records")
