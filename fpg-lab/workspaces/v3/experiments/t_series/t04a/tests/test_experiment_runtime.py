import json

import pytest
from infrastructure.ai_communication.contracts import OperationStatus, Response
from infrastructure.experiment_runtime import ExperimentConfig, ExperimentSession

CONTEXT = type("Context", (), {"id": "test-context"})()
CANDIDATE = json.dumps({
    "schema_version": 1,
    "rooms": [{"id": "r1", "type": "bedroom", "polygon": [[0, 0], [40, 0], [40, 40], [0, 40]]}],
    "openings": [],
})


def result(context, document, *, validity="valid", score=91, evaluation_id="ev-1"):
    return Response("evaluate_candidate", context.id, OperationStatus.OK, data={
        "evaluation_id": evaluation_id,
        "validity": validity,
        "quality": {"score": score, "score_availability": "available" if score is not None else "unavailable"},
        "provenance": {"candidate_fingerprint": "official-fingerprint"},
    })


def session(tmp_path, *, max_evaluations=3, duration=60):
    config = ExperimentConfig("runtime-test", tmp_path / "requirements.toml", tmp_path / "policy.toml",
                              max_duration_seconds=duration, max_evaluations=max_evaluations,
                              recording_root=tmp_path / "records")
    return ExperimentSession(CONTEXT, config, {"requirements_source": "preset"})


def test_evaluations_are_persisted_and_identical_geometry_is_deduplicated(tmp_path):
    run = session(tmp_path)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.call("evaluate_candidate", result, CANDIDATE)

    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert len(record["evaluations"]) == 2
    assert record["evaluations"][0]["candidate_fingerprint"] == record["evaluations"][1]["candidate_fingerprint"]
    assert len(record["candidate_geometry"]) == 1
    assert record["best_candidate"]["evaluation_sequence"] == 1
    assert run.status()["target_achieved"] is True
    assert len((tmp_path / "records/runtime-test/activity.jsonl").read_text().splitlines()) > 2


def test_malformed_submission_counts_and_records_error_but_not_geometry(tmp_path):
    run = session(tmp_path, max_evaluations=1)
    run.call("evaluate_candidate", result, "not json")

    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert run.status()["evaluation_count"] == 1
    assert record["evaluations"][0]["outcome"] == "malformed"
    assert record["evaluations"][0]["parse_error"]
    assert not record["candidate_geometry"]
    assert run.call("evaluate_candidate", result, CANDIDATE).status is OperationStatus.UNAVAILABLE


def test_assistance_calls_do_not_create_candidate_history(tmp_path):
    run = session(tmp_path)
    run.call("get_task_context", lambda context: Response("get_task_context", context.id, OperationStatus.OK, data={}))
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["evaluations"] == []
    assert run.status()["evaluation_count"] == 0


def test_duration_budget_blocks_assistance_but_keeps_status_readable(tmp_path):
    run = session(tmp_path, duration=0.001)
    import time
    time.sleep(0.01)

    response = run.call("get_task_context", lambda context: Response("get_task_context", context.id, OperationStatus.OK, data={}))
    assert response.status is OperationStatus.UNAVAILABLE
    assert run.status()["budget_reason"] == "time_budget_exhausted"


def test_experiment_ids_do_not_overwrite_existing_records(tmp_path):
    session(tmp_path)
    with pytest.raises(FileExistsError):
        session(tmp_path)


@pytest.mark.parametrize("validity", ["invalid", "undetermined"])
def test_nonvalid_evaluations_are_retained_but_never_become_best(tmp_path, validity):
    run = session(tmp_path)
    run.call("evaluate_candidate", lambda context, document: result(
        context, document, validity=validity, score=99
    ), CANDIDATE)

    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["evaluations"][0]["validity"] == validity
    assert record["evaluations"][0]["candidate_geometry_ref"] in record["candidate_geometry"]
    assert record["best_candidate"] is None


def test_valid_candidate_without_score_is_reported_without_inventing_one(tmp_path):
    run = session(tmp_path)
    run.call("evaluate_candidate", lambda context, document: result(context, document, score=None), CANDIDATE)

    status = run.status()
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert status["best_valid_score"] is None
    assert status["valid_candidate_count"] == 1
    assert status["valid_candidates_without_score"] == 1
    assert record["best_candidate"] is None


def test_candidate_snapshot_is_durable_before_evaluator_call_starts(tmp_path):
    run = session(tmp_path)

    def evaluator(context, document):
        record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
        assert len(record["evaluations"]) == 1
        assert len(record["candidate_geometry"]) == 1
        assert record["evaluations"][0]["outcome"] == "pending"
        return result(context, document)

    run.call("evaluate_candidate", evaluator, CANDIDATE)


def test_equal_scores_keep_the_first_candidate_and_completion_is_recorded(tmp_path):
    run = session(tmp_path)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.complete("finished")

    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["best_candidate"]["evaluation_sequence"] == 1
    assert record["status"] == "completed"
    assert record["completion_note"] == "finished"


def test_graceful_interruption_and_failure_are_not_marked_completed(tmp_path):
    interrupted = session(tmp_path)
    interrupted.close()
    interrupted_record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert interrupted_record["status"] == "interrupted"
    assert interrupted_record["status"] != "completed"

    failed_config = ExperimentConfig(
        "failed-run", tmp_path / "requirements.toml", tmp_path / "policy.toml",
        recording_root=tmp_path / "records",
    )
    failed = ExperimentSession(CONTEXT, failed_config, {"requirements_source": "preset"})
    failed.fail("test failure")
    failed_record = json.loads((tmp_path / "records/failed-run/experiment.json").read_text())
    assert failed_record["status"] == "failed"
    assert failed_record["failure_detail"] == "test failure"
