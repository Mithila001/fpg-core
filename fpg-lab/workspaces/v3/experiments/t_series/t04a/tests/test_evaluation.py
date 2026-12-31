from dataclasses import replace
from pathlib import Path

import pytest
from infrastructure.evaluation import (
    load_policy_file,
    load_policy_toml,
    parse_candidate_json,
    parse_requirements_json,
    parse_requirements_toml,
    validate_requirements,
)
from infrastructure.evaluation.contracts import ContractError
from infrastructure.evaluation.engine import MANDATORY, _recess_result, evaluate
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]


def test_policy_and_requirement_presets_are_independently_versioned():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    full = parse_requirements_toml((ROOT / "requirements.default.toml").read_text(encoding="utf-8"))
    average = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    assert policy.fingerprint
    assert len(full.rooms) == 10
    assert len(average.rooms) == 8
    assert full.buildable != average.buildable or full.size == average.size


def test_policy_rejects_unknown_fields_and_contradictory_room_ranges():
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    with pytest.raises(ContractError, match="unsupported"):
        load_policy_toml(text.replace("coordinate_step = 0.01", "coordinate_step = 0.01\nunknown_tolerance = 1"))
    with pytest.raises(ContractError, match="minimum exceeds maximum"):
        load_policy_toml(text.replace("min_area = 850\nmax_area = 1100", "min_area = 1200\nmax_area = 1100", 1))


def test_candidate_rejects_duplicate_keys_unknown_fields_and_fine_coordinates():
    with pytest.raises(ContractError, match="duplicate key"):
        parse_candidate_json('{"schema_version":1,"rooms":[],"rooms":[],"openings":[]}')
    with pytest.raises(ContractError, match="unsupported fields"):
        parse_candidate_json('{"schema_version":1,"rooms":[],"openings":[],"score":100}')
    with pytest.raises(ContractError, match="0.01"):
        parse_candidate_json('{"schema_version":1,"rooms":[{"id":"r1","type":"bedroom","polygon":[[0,0],[10.001,0],[10,10],[0,10]]}],"openings":[]}')
    with pytest.raises(ContractError, match="must be an object"):
        parse_candidate_json('{"schema_version":1,"rooms":[null],"openings":[]}')


def test_trusted_requirements_reject_unknown_fields_and_invalid_boundary():
    requirements = (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    with pytest.raises(ContractError, match="unsupported fields"):
        parse_requirements_json(requirements.replace('"size": "medium",', '"size": "medium", "weights": {},'))
    invalid = requirements.replace('"width": 200, "length": 150', '"width": -200, "length": 150')
    with pytest.raises(ContractError, match="dimensions must be positive"):
        parse_requirements_json(invalid)


def test_trusted_requirements_must_fit_selected_policy_inventory():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    document = '{"schema_version":1,"size":"medium","buildable":{"front":"south","rectangle":{"width":100,"length":100}},"rooms":[{"id":"living","type":"living_room"}]}'
    with pytest.raises(ContractError, match="policy allows"):
        validate_requirements(parse_requirements_json(document), policy)


def test_empty_candidate_is_invalid_and_reports_every_mandatory_rule():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    result = evaluate(parse_candidate_json('{"schema_version":1,"rooms":[],"openings":[]}'), requirements, policy=policy)
    assert result.validity == "invalid"
    assert tuple(rule.rule_id for rule in result.rules) == MANDATORY
    assert result.measurements["quality_score"] is None


def test_hand_authored_valid_layout_needs_no_hallway():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    result = evaluate(candidate, requirements, policy=policy)
    assert result.validity == "valid", [(rule.rule_id, rule.status, rule.reason, rule.findings) for rule in result.rules]


def test_input_order_does_not_change_result_provenance_or_rule_order():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate = parse_candidate_json(candidate_text)
    requirements = parse_requirements_json(requirements_text)
    first = evaluate(candidate, requirements, policy=policy)
    second = evaluate(
        replace(candidate, rooms=tuple(reversed(candidate.rooms)), openings=tuple(reversed(candidate.openings))),
        replace(requirements, rooms=tuple(reversed(requirements.rooms))),
        policy=policy,
    )
    assert first.provenance == second.provenance
    assert first.rules == second.rules


def _fixture_inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate_text = (ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    requirements_text = (ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
    return policy, candidate_text, requirements_text


def test_l_shaped_room_uses_contained_primary_region_not_bounding_box():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace(
        '[[60, 0], [95, 0], [95, 40], [60, 40]]',
        '[[60, 0], [95, 0], [95, 40], [70, 40], [70, 30], [60, 30]]',
    ).replace(
        '[[60, 40], [95, 40], [95, 75], [60, 75]]',
        '[[60, 30], [70, 30], [70, 40], [95, 40], [95, 75], [60, 75]]',
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    statuses = {item.rule_id: item.status for item in result.rules}
    assert statuses["GE-01"] == "pass"
    assert statuses["DM-02"] == "pass"
    assert result.validity == "valid", [(item.rule_id, item.status, item.reason) for item in result.rules if item.status in {"fail", "undetermined"}]


def test_nonrectangular_buildable_boundary_accepts_contained_plan():
    policy, candidate_text, requirements_text = _fixture_inputs()
    requirements_text = requirements_text.replace(
        '"rectangle": {"origin": [0, 0], "width": 200, "length": 150}',
        '"polygon": [[0, 0], [200, 0], [200, 150], [20, 150], [0, 130]]',
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    assert result.validity == "valid"


def test_overlap_outside_geometry_and_self_intersection_are_reported():
    policy, candidate_text, requirements_text = _fixture_inputs()
    requirements = parse_requirements_json(requirements_text)
    overlapping = candidate_text.replace('[[40, 0], [60, 0], [60, 40], [40, 40]]', '[[35, 0], [60, 0], [60, 40], [35, 40]]')
    result = evaluate(parse_candidate_json(overlapping), requirements, policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "GE-03").status == "fail"
    outside = requirements_text.replace('"width": 200, "length": 150', '"width": 90, "length": 70')
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(outside), policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "GE-02").status == "fail"
    crossed = candidate_text.replace('[[60, 40], [95, 40], [95, 75], [60, 75]]', '[[60, 40], [95, 75], [95, 40], [60, 75]]')
    result = evaluate(parse_candidate_json(crossed), requirements, policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "GE-01").status == "fail"


def test_window_does_not_count_as_a_traversable_connection():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace('"kind": "door", "role": "connection", "segment": [[40, 14]', '"kind": "window", "role": "connection", "segment": [[40, 14]', 1)
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "OP-01").status == "fail"
    assert next(rule for rule in result.rules if rule.rule_id == "CI-01").status == "fail"


def test_grouped_window_spacing_without_group_identity_is_undetermined():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace(
        '"openings": [',
        '"openings": ['
        '{"id":"window_1","kind":"window","role":"daylight","segment":[[0,2],[0,10]],"rooms":["living"]},'
        '{"id":"window_2","kind":"window","role":"daylight","segment":[[0,12],[0,20]],"rooms":["living"]},',
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    opening_rule = next(item for item in result.rules if item.rule_id == "OP-04")
    assert opening_rule.status == "undetermined"
    assert opening_rule.findings[0].code == "WINDOW_GROUPING_UNSPECIFIED"


def test_deep_narrow_inward_recess_fails_its_measured_policy_limit():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    u_shape = Polygon([(0, 0), (100, 0), (100, 100), (60, 100), (60, 20), (40, 20), (40, 100), (0, 100)])
    result = _recess_result(u_shape, policy)
    assert result.status == "fail"
    assert result.findings[0].code == "RECESS_TOO_DEEP"
