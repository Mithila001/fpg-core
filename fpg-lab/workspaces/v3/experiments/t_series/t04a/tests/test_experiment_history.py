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
    assert data == {"sequence": [1, 2, 3], "score": [71, None, 66], "best": [71, 71, 71]}
