import json

from infrastructure.experiment_history import ExperimentHistory, quality_progression


def test_history_tolerates_incomplete_replacement_and_legacy_record(tmp_path):
    run = tmp_path / "records" / "legacy"
    run.mkdir(parents=True)
    (run / "experiment.json").write_text('{"experiment_id":"legacy","status":"active"', encoding="utf-8")
    (run / "experiment.json.tmp").write_text("partial", encoding="utf-8")
    history = ExperimentHistory(tmp_path / "records")
    assert history.list_experiments() == []
    (run / "experiment.json").write_text(json.dumps({
        "experiment_id": "legacy", "status": "active", "created_at": "2026-01-01T00:00:00Z",
        "evaluations": [{"evaluation_sequence": 1, "outcome": "malformed"}],
    }), encoding="utf-8")
    record = history.load("legacy")
    assert record and history.requirements("legacy") is None
    assert history.evaluations("legacy")[0]["outcome"] == "malformed"
    assert history.evidence("legacy", history.evaluations("legacy")[0]) is None


def test_quality_progression_preserves_missing_score_observations():
    data = quality_progression([
        {"evaluation_sequence": 1, "validity": "valid", "quality_score_available": True, "quality_score": 71},
        {"evaluation_sequence": 2, "validity": "invalid", "quality_score_available": False, "quality_score": None},
        {"evaluation_sequence": 3, "validity": "valid", "quality_score_available": True, "quality_score": 66},
    ])
    assert data == {"sequence": [1, 2, 3], "score": [71, None, 66], "best": [None, None, None],
                    "final_score": [None, None, None], "best_final": [None, None, None]}


def test_progression_uses_accepted_final_score_for_best():
    data = quality_progression([
        {"evaluation_sequence": 1, "validity": "valid", "quality_score_available": True,
         "quality_score": 99, "acceptance_status": "rejected", "evaluation": {"final_score": 40}},
        {"evaluation_sequence": 2, "validity": "valid", "quality_score_available": True,
         "quality_score": 80, "acceptance_status": "accepted", "evaluation": {"final_score": 90}},
        {"evaluation_sequence": 3, "validity": "valid", "quality_score_available": True,
         "quality_score": 95, "acceptance_status": "accepted", "evaluation": {"final_score": 85}},
    ])
    assert data["score"] == [99, 80, 95]
    assert data["best"] == [None, 80, 80]
    assert data["best_final"] == [None, 90, 90]


def test_history_rejects_invalid_identities_and_tolerates_malformed_references(tmp_path):
    root = tmp_path / "records"
    run = root / "one"
    run.mkdir(parents=True)
    path = run / "experiment.json"
    history = ExperimentHistory(root)
    path.write_text(json.dumps({"experiment_id": "other", "schema_version": 1}), encoding="utf-8")
    assert history.list_experiments() == []
    assert history.load("one") is None
    assert history.load("..") is None
    assert history.evidence("..", {"detailed_evidence_ref": "secret"}) is None

    path.write_text(json.dumps({
        "experiment_id": "one", "schema_version": 99,
        "trusted_task_snapshot": {"requirements": {"front": []}},
        "candidate_geometry": {"broken": {"rooms": [None], "openings": []}},
        "evaluations": [None, {"evaluation_sequence": []},
                        {"evaluation_sequence": 1, "candidate_geometry_ref": []}],
    }), encoding="utf-8")
    record = history.load("one")
    assert record and "Unsupported" in record["reader_limitations"][0]
    items = history.evaluations("one", record=record)
    assert len(items) == 1
    assert history.candidate("one", items[0], record=record) is None
    assert history.candidate("one", {"candidate_geometry_ref": "broken"}, record=record) is None
    assert history.requirements("one", record=record) is None
    assert history.evidence("one", {"detailed_evidence_ref": "../secret"}) is None
    assert history.evidence("one", {"detailed_evidence_ref": "missing.json"}) is None
    assert history.evidence("one", {"detailed_evidence_ref": "bad\u0000path"}) is None


def test_snapshot_reader_uses_supplied_record_without_reloading(tmp_path):
    history = ExperimentHistory(tmp_path)
    snapshot = {"evaluations": [{"evaluation_sequence": 1}], "candidate_geometry": {},
                "trusted_task_snapshot": {}}
    assert history.evaluations("missing", record=snapshot) == snapshot["evaluations"]
    assert history.candidate("missing", snapshot["evaluations"][0], record=snapshot) is None
    assert history.requirements("missing", record=snapshot) is None


def test_history_preserves_terminal_outcome_and_target_summary(tmp_path):
    run = tmp_path / "records" / "finished"
    run.mkdir(parents=True)
    record = {
        "schema_version": 1, "experiment_id": "finished", "status": "budget_exhausted",
        "target_achieved": False, "termination_reason": "evaluation_budget_exhausted",
        "status_summary": {"target_achieved": False, "best_accepted_candidate_available": True,
                           "best_accepted_score": 74, "remaining_evaluations": 0},
    }
    (run / "experiment.json").write_text(json.dumps(record), encoding="utf-8")
    loaded = ExperimentHistory(tmp_path / "records").load("finished")
    assert loaded["status"] == "budget_exhausted"
    assert loaded["target_achieved"] is False
    assert loaded["termination_reason"] == "evaluation_budget_exhausted"
    assert loaded["status_summary"]["best_accepted_candidate_available"] is True
    assert loaded["status_summary"]["best_accepted_score"] == 74


def test_observability_summary_derives_history_and_keeps_missing_telemetry_unavailable(tmp_path):
    root = tmp_path / "records"
    run = root / "sample"
    run.mkdir(parents=True)
    record = {
        "experiment_id": "sample", "status": "completed", "target_achieved": True,
        "target_achieved_elapsed_seconds": 12.5, "elapsed_seconds": 14.0,
        "termination_reason": "target_achieved",
        "status_summary": {"best_accepted_candidate_available": True},
        "execution_configuration": {"target_metric": "raw_functional_score",
                                    "target_quality_score": 80, "max_evaluations": 5},
        "best_candidate": {"acceptance_status": "accepted", "final_score": 85},
        "evaluations": [
            {"evaluation_sequence": 1, "candidate_fingerprint": "a", "validity": "invalid",
             "submitted_elapsed_seconds": 2.0, "elapsed_seconds": 2.5, "completed_at": "t1",
             "evaluation": {"foundational": {"status": "pass"}, "critical": {"status": "fail"}},
             "acceptance_status": "rejected"},
            {"evaluation_sequence": 2, "candidate_fingerprint": "b", "validity": "valid",
             "submitted_elapsed_seconds": 6.0, "elapsed_seconds": 7.0, "completed_at": "t2",
             "acceptance_status": "accepted",
             "evaluation": {"final_score": 82}},
            {"evaluation_sequence": 3, "candidate_fingerprint": "b", "validity": "valid",
             "submitted_elapsed_seconds": 9.0, "elapsed_seconds": 10.0, "completed_at": "t3",
             "acceptance_status": "accepted",
             "evaluation": {"final_score": 85}},
        ],
    }
    (run / "experiment.json").write_text(json.dumps(record), encoding="utf-8")
    history = ExperimentHistory(root)
    summary = history.observability_summary("sample")
    assert summary["objective"]["architecturally_accepted"] is True
    assert summary["objective"]["target_achieved"] is True
    assert summary["objective"]["target_metric"] == "raw_functional_score"
    assert summary["exploration"]["evaluations_consumed"] == 3
    assert summary["exploration"]["distinct_candidates"] == 2
    assert summary["exploration"]["repeated_candidate_evaluations"] == 1
    assert summary["exploration"]["first_valid_elapsed_seconds"] == 2.5
    assert summary["exploration"]["first_accepted_elapsed_seconds"] == 7.0
    assert summary["exploration"]["target_achieved_elapsed_seconds"] == 12.5
    assert summary["exploration"]["evaluation_intervals_seconds"] == [4.0, 3.0]
    assert summary["interactions"] is None

    (run / "mcp_interactions.json").write_text(json.dumps({
        "total": 4, "by_capability": {"get_status": 2, "evaluate_candidate": 2},
        "by_outcome": {"ok": 3, "rejected": 1}, "request_bytes": 120,
        "response_bytes": 350, "direct_candidate_requests": 1,
        "reference_candidate_requests": 1, "repeated_requests": 1,
        "repetition_complete": True, "rejected_completions": 1,
    }), encoding="utf-8")
    summary = history.observability_summary("sample")
    assert summary["interactions"]["total"] == 4
    assert summary["interactions"]["request_bytes"] == 120
    assert summary["interactions"]["rejected_completions"] == 1
