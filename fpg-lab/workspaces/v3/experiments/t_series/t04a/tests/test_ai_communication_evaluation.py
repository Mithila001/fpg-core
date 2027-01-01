from dataclasses import replace
from pathlib import Path

from infrastructure.ai_communication.context import create_task_context
from infrastructure.ai_communication.evaluation import evaluate_candidate, get_evaluation_details
from infrastructure.evaluation import load_policy_file, parse_requirements_json

ROOT = Path(__file__).resolve().parents[1]


def _context():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return create_task_context(requirements, policy)


def test_evaluation_snapshot_and_focused_evidence_are_bound_to_context(monkeypatch):
    import infrastructure.ai_communication.evaluation as module

    context = _context()
    document = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    response = evaluate_candidate(context, document)
    assert response.status.value == "ok"
    data = response.data
    assert data["input_status"] == "accepted"
    assert data["validity"] == "valid"
    assert data["evaluation"]["foundational"]["status"] == "pass"
    assert data["evaluation"]["critical"]["status"] == "pass"
    assert data["evaluation"]["functional"]["status"] in {"measured", "not_scored"}
    assert data["evaluation"]["final_score_availability"] == (
        "available" if data["evaluation"]["final_score"] is not None else "unavailable"
    )
    assert data["evaluator_version"] == data["provenance"]["evaluator_version"]
    assert data["quality"]["score"] is not None
    assert data["evaluation_id"].startswith("ev_")
    assert "measurements" not in data["mandatory"]["violations"][0] if data["mandatory"]["violations"] else True
    assert all("measurements" not in item and "findings" not in item for item in data["quality_deficiencies"])
    serialized = response.to_dict()
    assert serialized["data"]["provenance"]["candidate_fingerprint"]
    assert evaluate_candidate(context, document).data["evaluation_id"] == data["evaluation_id"]

    def no_re_evaluation(*args, **kwargs):
        raise AssertionError("evidence retrieval must use the stored result")

    monkeypatch.setattr(module, "evaluate", no_re_evaluation)
    details = get_evaluation_details(context, data["evaluation_id"], rule_ids=["GE-01"])
    assert details.status.value == "ok"
    assert [rule["rule_id"] for rule in details.data["rules"]] == ["GE-01"]
    assert details.data["rules"][0]["stage"] == "foundational"
    assert details.data["rules"][0]["category"] == "GE"
    quality = get_evaluation_details(context, data["evaluation_id"], rule_ids=("SH-01",), classification="quality")
    assert "effective_weight" in quality.data["rules"][0]


def test_focused_finding_retrieval_does_not_include_unrelated_measurements():
    context = _context()
    document = (ROOT / "fixtures/invalid_outside_boundary.candidate.json").read_text(encoding="utf-8")
    data = evaluate_candidate(context, document).data
    finding = data["mandatory"]["violations"][0]["findings"][0]
    details = get_evaluation_details(context, data["evaluation_id"], finding_refs=[finding["finding_ref"]])
    assert details.data["evidence_available"]
    assert all(rule["measurements"] is None for rule in details.data["rules"])
    assert details.data["reference_status"] == "evidence_available"

    other_context = replace(context, id="different-context")
    mismatch = get_evaluation_details(other_context, data["evaluation_id"])
    assert mismatch.status.value == "unavailable"
    assert mismatch.data["reference_status"] == "context_mismatch"


def test_malformed_candidate_returns_structured_input_error():
    response = evaluate_candidate(_context(), '{"schema_version":1,"rooms":[],"openings":[],"score":3}')
    assert response.status.value == "invalid_input"
    assert response.error.code == "invalid_candidate"


def test_invalid_candidate_preserves_canonical_failures_and_score_availability():
    context = _context()
    document = (ROOT / "fixtures/invalid_outside_boundary.candidate.json").read_text(encoding="utf-8")
    response = evaluate_candidate(context, document)
    assert response.status.value == "ok"
    assert response.data["validity"] == "invalid"
    assert response.data["quality"]["score_availability"] == "unavailable"
    assert response.data["quality"]["diagnostic_only"] is True
    assert any(item["rule_id"] == "GE-02" for item in response.data["mandatory"]["violations"])


def test_colliding_results_are_retained_and_focused_evidence_is_safe(monkeypatch):
    import infrastructure.ai_communication.evaluation as module
    from infrastructure.ai_communication import get_evaluation_details as public_details

    context = _context()
    document = (ROOT / "fixtures/invalid_outside_boundary.candidate.json").read_text(encoding="utf-8")
    first = evaluate_candidate(context, document)
    original = module.evaluate
    monkeypatch.setattr(module, "evaluate", lambda *args, **kwargs: replace(original(*args, **kwargs), validity="undetermined"))
    second = evaluate_candidate(context, document)
    assert first.data["evaluation_id"] != second.data["evaluation_id"]
    assert module._SNAPSHOTS[first.data["evaluation_id"]].result.validity == first.data["validity"]
    assert module._SNAPSHOTS[second.data["evaluation_id"]].result.validity == "undetermined"
    full = public_details(context, first.data["evaluation_id"])
    finding = next(f for rule in full.data["rules"] for f in rule["findings"] if f["subjects"])
    room = next(room.id for room in module._SNAPSHOTS[first.data["evaluation_id"]].candidate.rooms if room.id in finding["subjects"])
    focused = public_details(context, first.data["evaluation_id"], finding_refs=[finding["finding_ref"]], room_ids=[room])
    assert focused.status.value == "ok"
    assert all(rule["measurements"] is None and all(f["finding_ref"] == finding["finding_ref"] for f in rule["findings"]) for rule in focused.data["rules"])
    for candidate_room in module._SNAPSHOTS[first.data["evaluation_id"]].candidate.rooms:
        assert public_details(context, first.data["evaluation_id"], room_ids=[candidate_room.id]).status.value == "ok"
    valid_document = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    valid_id = evaluate_candidate(context, valid_document).data["evaluation_id"]
    full_shape = public_details(context, valid_id, rule_ids=["SH-01"]).data["rules"][0]["measurements"]["rooms"]
    selected = full_shape[0]["room_id"]
    shape = public_details(context, valid_id, rule_ids=["SH-01"], room_ids=[selected])
    assert shape.data["rules"][0]["measurements"]["rooms"] == [full_shape[0]]
    assert module._filter_evidence({"rooms": [{"room_id": "a", "score": 1}, {"room_id": "b", "score": 2}]}, {"a"}) == {"rooms": [{"room_id": "a", "score": 1}]}
    assert module._filter_evidence({"routes": [{"source": "a", "target": "b", "opening_ids": ["door"]}]}, {"a"}) is not None

