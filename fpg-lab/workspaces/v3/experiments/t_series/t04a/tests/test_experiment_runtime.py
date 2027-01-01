import json
from pathlib import Path

import pytest
from infrastructure.ai_communication.contracts import OperationStatus, Response
from infrastructure.evaluation.contracts import parse_candidate_json
from infrastructure.evaluation.domain import fingerprint
from infrastructure.experiment_runtime import ExperimentConfig, ExperimentSession

CONTEXT = type("Context", (), {"id": "test-context"})()
CANDIDATE = json.dumps({
    "schema_version": 1,
    "rooms": [{"id": "r1", "type": "bedroom", "polygon": [[0, 0], [40, 0], [40, 40], [0, 40]]}],
    "openings": [],
})


def result(context, document, *, validity="valid", score=91, evaluation_id="ev-1",
           acceptance="accepted", final=None):
    return Response("evaluate_candidate", context.id, OperationStatus.OK, data={
        "evaluation_id": evaluation_id,
        "validity": validity,
        "acceptance_status": acceptance,
        "evaluation": {"raw_functional_score": score, "final_score": final if final is not None else score},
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

    def evaluate_submitted(context, document):
        response = result(context, document)
        response.data["provenance"]["candidate_fingerprint"] = fingerprint(parse_candidate_json(document))
        return response

    run.call("evaluate_candidate", evaluate_submitted, CANDIDATE)
    run.call("evaluate_candidate", evaluate_submitted, CANDIDATE)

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


def test_candidate_reference_reuses_geometry_without_changing_evaluation_accounting(tmp_path):
    run = session(tmp_path, max_evaluations=2)

    def inspect(context, candidate_document):
        return Response("get_connectivity", context.id, OperationStatus.OK,
                        data={"candidate_fingerprint": fingerprint(parse_candidate_json(candidate_document))})

    direct = run.call("get_connectivity", inspect, candidate_document=CANDIDATE)
    reference = direct.data["candidate_reference"]
    reused = run.call("get_connectivity", inspect, candidate_reference=reference)
    assert reused.data["candidate_fingerprint"] == direct.data["candidate_fingerprint"]
    assert run.status()["evaluation_count"] == 0

    modified = CANDIDATE.replace("[40, 40]", "[41, 40]")
    changed = run.call("get_connectivity", inspect, candidate_document=modified)
    assert changed.data["candidate_reference"] != reference
    assert run.call("get_connectivity", inspect, candidate_reference=reference).data["candidate_fingerprint"] == direct.data["candidate_fingerprint"]

    evaluated = run.call("evaluate_candidate", lambda context, candidate_document:
                         result(context, candidate_document), candidate_reference=reference)
    assert evaluated.status is OperationStatus.OK
    assert evaluated.data["candidate_reference"] == reference
    assert run.status()["evaluation_count"] == 1
    run.call("evaluate_candidate", lambda context, candidate_document:
             result(context, candidate_document), candidate_reference=changed.data["candidate_reference"])
    assert run.status()["evaluation_count"] == 2
    blocked = run.call("evaluate_candidate", lambda context, candidate_document:
                       result(context, candidate_document), candidate_reference=reference)
    assert blocked.status is OperationStatus.UNAVAILABLE


def test_candidate_reference_preserves_decimal_scale_in_geometry_identity(tmp_path):
    run = session(tmp_path)
    document = CANDIDATE.replace("[0, 0]", "[0.00, 0.00]").replace("[40, 0]", "[40.00, 0.00]")

    def inspect(context, candidate_document):
        return Response("get_connectivity", context.id, OperationStatus.OK,
                        data={"candidate_fingerprint": fingerprint(parse_candidate_json(candidate_document))})

    direct = run.call("get_connectivity", inspect, candidate_document=document)
    reused = run.call("get_connectivity", inspect, candidate_reference=direct.data["candidate_reference"])
    assert reused.data["candidate_fingerprint"] == direct.data["candidate_fingerprint"]


def test_reference_is_omitted_when_canonical_document_exceeds_parser_limit(tmp_path, monkeypatch):
    import infrastructure.experiment_runtime as runtime

    # Simulate a canonical projection over the input bound without a huge fixture.
    monkeypatch.setattr(runtime, "MAX_DOCUMENT_BYTES", 1)
    run = session(tmp_path)
    response = run.call("evaluate_candidate", result, CANDIDATE)
    assert response.status is OperationStatus.OK
    assert "candidate_reference" not in response.data
    assert any("reference size limit" in limitation for limitation in response.limitations)
    saved = run._record["evaluations"][0]
    assert saved["candidate_geometry_ref"] in run._record["candidate_geometry"]


def test_assistance_retention_cap_keeps_old_references_and_allows_direct_analysis(tmp_path, monkeypatch):
    import infrastructure.experiment_runtime as runtime

    monkeypatch.setattr(runtime, "_MAX_ASSISTANCE_CANDIDATES", 1)
    run = session(tmp_path)

    def inspect(context, candidate_document):
        return Response("get_connectivity", context.id, OperationStatus.OK,
                        data={"candidate_fingerprint": fingerprint(parse_candidate_json(candidate_document))})

    first = run.call("get_connectivity", inspect, candidate_document=CANDIDATE)
    second_document = CANDIDATE.replace("[40, 40]", "[41, 40]")
    second = run.call("get_connectivity", inspect, candidate_document=second_document)
    assert "candidate_reference" in first.data
    assert "candidate_reference" not in second.data
    assert any("reference limit was reached" in item for item in second.limitations)
    assert run.call("get_connectivity", inspect, candidate_reference=first.data["candidate_reference"]).status is OperationStatus.OK


def test_candidate_references_reject_conflicts_unknown_and_cross_experiment(tmp_path):
    run = session(tmp_path)
    call = lambda **kwargs: run.call("get_connectivity", lambda context, **values:
        Response("get_connectivity", context.id, OperationStatus.OK, data={}), **kwargs)
    assert call(candidate_reference="cand_other_abc").error.code == "invalid_candidate_reference"
    assert call(candidate_reference="cand_runtime-test_abc").error.code == "invalid_candidate_reference"
    assert call(candidate_reference=f"cand_runtime-test_{'a' * 64}").error.code == "unknown_candidate_reference"
    assert call(candidate_document=CANDIDATE,
                candidate_reference=f"cand_runtime-test_{'a' * 64}").error.code == "ambiguous_candidate"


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
    assert status["best_accepted_candidate_available"] is True
    assert record["best_candidate"]["quality_score"] is None


def test_accepted_candidate_without_final_score_is_retained(tmp_path):
    run = session(tmp_path)
    def result_without_final(context, document):
        response = result(context, document, score=92)
        response.data["evaluation"]["final_score"] = None
        return response

    run.call("evaluate_candidate", result_without_final, CANDIDATE)

    status = run.status()
    record = json.loads(run._record_path.read_text())
    assert status["target_achieved"] is True
    assert status["best_accepted_candidate_available"] is True
    assert status["best_accepted_score"] == 92
    assert status["best_final_score"] is None
    assert record["best_candidate"]["evaluation_sequence"] == 1


def test_candidate_snapshot_is_durable_before_evaluator_call_starts(tmp_path):
    run = session(tmp_path)

    def evaluator(context, document):
        record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
        assert len(record["evaluations"]) == 1
        assert len(record["candidate_geometry"]) == 1
        assert record["evaluations"][0]["outcome"] == "pending"
        return result(context, document)

    run.call("evaluate_candidate", evaluator, CANDIDATE)


def test_direct_evaluation_parses_once_for_runtime_retention(tmp_path, monkeypatch):
    import infrastructure.experiment_runtime as runtime

    run = session(tmp_path)
    original = runtime.parse_candidate_json
    parsed = []

    def counted(document):
        parsed.append(document)
        return original(document)

    monkeypatch.setattr(runtime, "parse_candidate_json", counted)
    run.call("evaluate_candidate", result, CANDIDATE)
    assert parsed == [CANDIDATE]


def test_equal_scores_keep_the_first_candidate_and_completion_is_recorded(tmp_path):
    run = session(tmp_path)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.complete("finished")

    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["best_candidate"]["evaluation_sequence"] == 1
    assert record["status"] == "completed"
    assert record["completion_note"] == "finished"


def test_completion_before_target_is_rejected_without_ending_exploration(tmp_path):
    run = session(tmp_path, max_evaluations=3)
    run.call("evaluate_candidate", lambda context, document: result(
        context, document, score=70, final=70), CANDIDATE)
    before = json.loads(run._record_path.read_text())

    decision = run.complete("done")

    after = json.loads(run._record_path.read_text())
    assert decision["completion_accepted"] is False
    assert decision["completion_reason"] == "target_not_achieved"
    assert decision["status"] == "active"
    assert decision["remaining_evaluations"] == 2
    assert after["status"] == "active"
    assert after["evaluations"] == before["evaluations"]
    assert after["best_candidate"] == before["best_candidate"]
    assert run.call("evaluate_candidate", result, CANDIDATE).status is OperationStatus.OK


def test_completion_after_target_preserves_best_candidate(tmp_path):
    run = session(tmp_path, max_evaluations=3)
    run.call("evaluate_candidate", result, CANDIDATE)

    decision = run.complete("target met")

    record = json.loads(run._record_path.read_text())
    assert decision["completion_accepted"] is True
    assert decision["completion_reason"] == "target_achieved"
    assert record["status"] == "completed"
    assert record["target_achieved"] is True
    assert record["best_candidate"]["evaluation_sequence"] == 1


def test_target_on_final_evaluation_is_kept_with_budget_terminal_outcome(tmp_path):
    run = session(tmp_path, max_evaluations=1)
    run.call("evaluate_candidate", result, CANDIDATE)

    decision = run.complete("target met")

    record = json.loads(run._record_path.read_text())
    assert decision["completion_accepted"] is False
    assert decision["completion_reason"] == "already_terminated"
    assert decision["status"] == "budget_exhausted"
    assert decision["target_achieved"] is True
    assert record["status"] == "budget_exhausted"
    assert record["target_achieved"] is True
    assert record["best_candidate"]["evaluation_sequence"] == 1


def test_selection_and_target_use_accepted_results_and_distinct_scores(tmp_path):
    run = session(tmp_path, max_evaluations=4)
    def submit(score, final, acceptance):
        run.call("evaluate_candidate", lambda context, document: result(
            context, document, score=score, final=final, acceptance=acceptance), CANDIDATE)

    submit(99, 40, "rejected")
    assert run.status()["target_achieved"] is False
    assert run.status()["best_final_score"] is None
    submit(80, 90, "accepted")
    submit(95, 85, "accepted")
    record = json.loads(run._record_path.read_text())
    assert record["best_candidate"]["evaluation_sequence"] == 2
    assert record["best_candidate"]["quality_score"] == 80
    assert record["best_candidate"]["final_score"] == 90
    assert record["evaluations"][0]["acceptance_status"] == "rejected"
    assert record["evaluations"][0]["evaluation"]["final_score"] == 40
    assert record["target_achieved"] is True
    assert record["status_summary"]["target_metric"] == "raw_functional_score"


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


def test_trusted_context_snapshot_and_status_are_persisted(tmp_path):
    session(tmp_path)
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["trusted_task_snapshot"]["context_id"] == CONTEXT.id
    assert record["status_summary"]["status"] == "active"
    assert "activity" not in record


def test_budget_exhaustion_cannot_be_overwritten_and_duration_is_frozen(tmp_path):
    run = session(tmp_path, max_evaluations=1)
    run.call("evaluate_candidate", result, CANDIDATE)
    run.complete("agent acknowledged")
    before = run.status()["elapsed_seconds"]
    import time
    time.sleep(0.01)
    after = run.status()["elapsed_seconds"]
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["status"] == "budget_exhausted"
    assert record["termination_reason"] == "evaluation_budget_exhausted"
    assert "agent_acknowledged_at" not in record
    assert after == before


def test_completion_after_time_limit_keeps_time_budget_termination(tmp_path):
    import time

    run = session(tmp_path, duration=0.001)
    time.sleep(0.01)
    run.complete("agent done")
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert record["status"] == "budget_exhausted"
    assert record["termination_reason"] == "time_budget_exhausted"
    assert "agent_acknowledged_at" not in record


def test_explicit_termination_requires_reason_and_preserves_unsuccessful_outcome(tmp_path):
    run = session(tmp_path)
    with pytest.raises(ValueError, match="non-empty"):
        run.terminate(" ")

    run.terminate("trusted task is unavailable")
    record = json.loads(run._record_path.read_text())
    assert record["status"] == "interrupted"
    assert record["target_achieved"] is False
    assert record["termination_detail"] == "trusted task is unavailable"


def test_activity_log_is_compacted_without_copying_history_into_record(tmp_path, monkeypatch):
    import infrastructure.experiment_runtime as runtime

    monkeypatch.setattr(runtime, "_MAX_ACTIVITY_BYTES", 1)
    monkeypatch.setattr(runtime, "_MAX_ACTIVITY_EVENTS", 2)
    run = session(tmp_path)
    for _ in range(2):
        run.call("get_task_context", lambda context: Response("get_task_context", context.id, OperationStatus.OK, data={}))
    path = tmp_path / "records/runtime-test/activity.jsonl"
    assert len(path.read_text().splitlines()) <= 2
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    assert "activity" not in record


def test_detailed_evidence_is_written_after_successful_evaluation(tmp_path):
    run = ExperimentSession(
        CONTEXT,
        ExperimentConfig("runtime-test", tmp_path / "requirements.toml", tmp_path / "policy.toml",
                         recording_root=tmp_path / "records"),
        {"requirements_source": "preset"},
        evidence_provider=lambda evaluation_id: {"evaluation_id": evaluation_id, "raw": {"checks": [1]}},
    )
    run.call("evaluate_candidate", result, CANDIDATE)
    record = json.loads((tmp_path / "records/runtime-test/experiment.json").read_text())
    item = record["evaluations"][0]
    evidence = json.loads((tmp_path / "records/runtime-test" / item["detailed_evidence_ref"]).read_text())
    assert evidence["raw"]["checks"] == [1]
    assert item["candidate_fingerprint"] == "official-fingerprint"
    assert item["submitted_document_fingerprint"]


def test_real_evaluator_result_is_persisted_without_a_second_evaluation(tmp_path, monkeypatch):
    import infrastructure.ai_communication.evaluation as ai_evaluation
    from infrastructure.ai_communication.context import create_task_context
    from infrastructure.evaluation import load_policy_file, parse_requirements_json
    from infrastructure.experiment_history import ExperimentHistory

    root = Path(__file__).resolve().parents[1]
    context = create_task_context(
        parse_requirements_json((root / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")),
        load_policy_file(root / "configuration.default.toml"),
    )
    submitted = json.loads((root / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    submitted["rooms"].reverse()
    document = json.dumps(submitted)
    real_evaluate = ai_evaluation.evaluate
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return real_evaluate(*args, **kwargs)

    monkeypatch.setattr(ai_evaluation, "evaluate", counted)
    run = ExperimentSession(
        context,
        ExperimentConfig("real-eval", tmp_path / "requirements.toml", tmp_path / "policy.toml",
                         recording_root=tmp_path / "records"),
        {"requirements_source": "fixture"},
        evidence_provider=lambda evaluation_id: ai_evaluation.detailed_evaluation_record(context, evaluation_id),
    )
    response = run.call("evaluate_candidate", ai_evaluation.evaluate_candidate, document)
    record = json.loads((tmp_path / "records/real-eval/experiment.json").read_text())
    item = record["evaluations"][0]
    evidence = json.loads((tmp_path / "records/real-eval" / item["detailed_evidence_ref"]).read_text())
    assert calls == [1]
    assert evidence["evaluation_id"] == response.data["evaluation_id"]
    assert evidence["result"]["rules"]
    assert item["candidate_fingerprint"] == response.data["provenance"]["candidate_fingerprint"]
    assert item["candidate_fingerprint"] == evidence["candidate_fingerprint"]
    assert item["submitted_candidate_fingerprint"] != item["candidate_fingerprint"]
    assert item["acceptance_status"] == response.data["acceptance_status"]
    assert item["evaluation"] == response.data["evaluation"]
    assert item["evaluation"]["final_score"] == evidence["result"]["final_score"]
    history = ExperimentHistory(tmp_path / "records")
    assert history.requirements("real-eval") is not None
    assert history.candidate("real-eval", item) is not None
    assert history.evidence("real-eval", item)["evaluation_id"] == response.data["evaluation_id"]


def test_target_and_evidence_are_published_with_best(tmp_path, monkeypatch):
    run = session(tmp_path)
    original = run._persist
    snapshots = []
    def capture():
        original()
        snapshots.append(json.loads(run._record_path.read_text()))
    monkeypatch.setattr(run, '_persist', capture)
    run.call('evaluate_candidate', result, CANDIDATE)
    for record in snapshots:
        if record['best_candidate']:
            assert record['target_achieved'] and record['status_summary']['target_achieved']
            assert record['evaluations'][0]['detailed_evidence_unavailable']
    events = [json.loads(line)['event'] for line in run._activity_path.read_text().splitlines()]
    assert events.count('target_achieved') == 1


def test_failed_geometry_survives_later_equivalent_evaluation(tmp_path):
    run = session(tmp_path)
    def fail(context, document):
        raise RuntimeError('failed')
    with pytest.raises(RuntimeError):
        run.call('evaluate_candidate', fail, CANDIDATE)
    original_ref = run._record['evaluations'][0]['candidate_geometry_ref']
    run.call('evaluate_candidate', result, CANDIDATE)
    record = json.loads(run._record_path.read_text())
    assert original_ref in record['candidate_geometry']
    assert record['evaluations'][0]['outcome'] == 'failed'


def test_budget_exhaustion_does_not_skip_pending_cleanup(tmp_path):
    run = session(tmp_path, max_evaluations=1)
    run._evaluations = 1
    run._start_evaluation_record(None, 'bad', 'bad')
    run.close()
    record = json.loads(run._record_path.read_text())
    assert record['status'] == 'budget_exhausted'
    assert record['evaluations'][0]['outcome'] == 'failed'
    assert record['evaluations'][0]['completed_at']


def test_failed_final_evaluation_exhausts_budget_and_keeps_failure_record(tmp_path):
    run = session(tmp_path, max_evaluations=1)
    def fail(context, document):
        raise RuntimeError("evaluation failed")

    with pytest.raises(RuntimeError, match="evaluation failed"):
        run.call("evaluate_candidate", fail, CANDIDATE)

    record = json.loads(run._record_path.read_text())
    assert record["status"] == "budget_exhausted"
    assert record["termination_reason"] == "evaluation_budget_exhausted"
    assert record["evaluations"][0]["outcome"] == "failed"


def test_invalid_unicode_is_recorded_as_failed_submission(tmp_path):
    run = session(tmp_path)
    def fail(context, document):
        raise UnicodeEncodeError('utf8', document, 0, 1, 'invalid')
    with pytest.raises(UnicodeEncodeError):
        run.call('evaluate_candidate', fail, '\ud800')
    record = json.loads(run._record_path.read_text())
    assert record['evaluations'][0]['outcome'] == 'failed'
