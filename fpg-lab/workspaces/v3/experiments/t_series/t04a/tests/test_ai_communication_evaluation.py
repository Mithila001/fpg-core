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
    assert data["acceptance_status"] == "accepted"
    assert data["evaluation"]["foundational"]["status"] == "pass"
    assert data["evaluation"]["critical"]["status"] == "pass"
    assert data["evaluation"]["functional"]["status"] in {"measured", "not_scored"}
    assert all("results" not in data["evaluation"][stage]
               for stage in ("foundational", "critical", "functional"))
    assert data["evaluation"]["final_score_availability"] == (
        "available" if data["evaluation"]["final_score"] is not None else "unavailable"
    )
    assert data["evaluation"]["raw_functional_score"] == data["quality"]["score"]
    assert data["quality"]["score_semantics"] == "raw_functional_quality"
    assert data["evaluation"]["final_score_semantics"] == "combined_final_score"
    assert data["evaluator_version"] == data["provenance"]["evaluator_version"]
    assert data["quality"]["score"] is not None
    assert data["quality"]["categories"]
    assert isinstance(data["quality"]["unavailable_rule_counts"], dict)
    assert data["evaluation_id"].startswith("ev_")
    assert "measurements" not in data["mandatory"]["violations"][0] if data["mandatory"]["violations"] else True
    assert all("measurements" not in item and "findings" not in item for item in data["quality_deficiencies"])
    serialized = response.to_dict()
    assert serialized["data"]["provenance"]["candidate_fingerprint"]
    from infrastructure.ai_communication.catalogue import get_capability
    advertised = set(get_capability("evaluate_candidate").output_fields)
    assert set(serialized["data"]) <= advertised
    assert {"acceptance_status", "evaluation"} <= advertised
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
    assert response.data["acceptance_status"] == "rejected"
    assert response.data["evaluation"]["foundational"]["status"] == "pass"
    assert response.data["evaluation"]["critical"]["status"] == "fail"
    assert response.data["evaluation"]["functional"]["status"] == "skipped"
    assert response.data["evaluation"]["raw_functional_score"] is None
    assert response.data["quality"]["score_availability"] == "unavailable"
    assert response.data["quality"]["diagnostic_only"] is True
    assert any(item["rule_id"] == "GE-02" for item in response.data["mandatory"]["violations"])
    assert all(item["stage"] == "critical" for item in response.data["mandatory"]["violations"])
    assert all("findings" not in item for item in response.data["mandatory"]["blocked_or_undetermined"])


def test_mandatory_feedback_bounds_findings_and_keeps_unresolved_rule_identity(monkeypatch):
    import infrastructure.ai_communication.evaluation as module
    from infrastructure.evaluation.domain import Finding

    context = _context()
    document = (ROOT / "fixtures/invalid_outside_boundary.candidate.json").read_text(encoding="utf-8")
    original = module.evaluate

    def with_large_failure(*args, **kwargs):
        result = original(*args, **kwargs)
        rules = []
        unresolved_added = False
        for rule in result.rules:
            if rule.status == "fail":
                findings = tuple(Finding(rule.rule_id, f"F-{index:02}", "Repeated fixture finding")
                                 for index in range(12))
                rule = replace(rule, findings=findings)
            elif rule.stage == "critical" and rule.status == "pass" and not unresolved_added:
                rule = replace(rule, status="undetermined", reason="measurement unavailable")
                unresolved_added = True
            rules.append(rule)
        quality_error = replace(result.quality_rules[0], status="error", reason="fixture evaluator failed")
        return replace(result, rules=tuple(rules), quality_rules=(quality_error, *result.quality_rules[1:]))

    monkeypatch.setattr(module, "evaluate", with_large_failure)
    data = evaluate_candidate(context, document).data
    failed = data["mandatory"]["violations"][0]
    assert len(failed["findings"]) == 8
    assert failed["findings_omitted"] == 4
    unresolved = data["mandatory"]["unresolved_rules"]
    assert len(unresolved) == 1
    assert unresolved[0]["status"] == "undetermined"
    assert unresolved[0]["rule_id"]
    assert unresolved[0]["reason"] == "measurement unavailable"
    assert unresolved[0]["details_reference"]["capability"] == "get_evaluation_details"
    assert len(data["quality_errors"]) == 1
    quality_error = data["quality_errors"][0]
    assert quality_error["reason"] == "fixture evaluator failed"
    assert quality_error["details_reference"]["rule_id"] == quality_error["rule_id"]
    detailed = get_evaluation_details(context, data["evaluation_id"], rule_ids=[failed["rule_id"]])
    assert len(detailed.data["rules"][0]["findings"]) == 12


def test_foundational_failure_skips_later_stages_and_keeps_scores_unavailable():
    import json

    context = _context()
    document = json.loads(
        (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    )
    # Extend the living room into the kitchen so foundational overlap validation fails.
    document["rooms"][0]["polygon"][1][0] = 45
    document["rooms"][0]["polygon"][2][0] = 45
    response = evaluate_candidate(context, json.dumps(document))

    assert response.status.value == "ok"
    data = response.data
    assert data["validity"] == "invalid"
    assert data["acceptance_status"] == "rejected"
    assert data["evaluation"]["foundational"]["status"] == "fail"
    assert data["evaluation"]["critical"]["status"] == "skipped"
    assert data["evaluation"]["functional"]["status"] == "skipped"
    assert data["evaluation"]["raw_functional_score"] is None
    assert data["evaluation"]["final_score"] is None
    assert data["evaluation"]["final_score_availability"] == "unavailable"
    assert data["quality"]["score"] is None
    assert data["quality"]["score_availability"] == "unavailable"
    assert data["quality"]["unavailable_rule_counts"] == {}
    blocked = data["mandatory"]["blocked_or_undetermined"]
    assert any(item["stage"] == "critical" and item["status"] == "skipped" for item in blocked)
    assert all(set(item) == {"stage", "status", "count"} and item["count"] > 0 for item in blocked)
    assert data["mandatory"]["unresolved_rules"] == []


def test_missing_main_entrance_aggregates_dependent_route_rules():
    import json

    context = _context()
    document = json.loads(
        (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    )
    document["openings"] = [item for item in document["openings"] if item["role"] != "main_entrance"]
    data = evaluate_candidate(context, json.dumps(document)).data
    assert any(item["rule_id"] == "OP-06" for item in data["mandatory"]["violations"])
    assert any(item["status"] == "blocked" for item in data["mandatory"]["blocked_or_undetermined"])
    assert not any(item["reason"] == "main entrance designation is missing or ambiguous"
                   for item in data["mandatory"]["unresolved_rules"])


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

