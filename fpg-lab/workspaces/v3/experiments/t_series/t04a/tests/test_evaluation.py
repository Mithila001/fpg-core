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
    assert load_policy_toml(text).data["evaluation"]["critical_score_ceiling"] == 50
    with pytest.raises(ContractError, match="less than 100"):
        load_policy_toml(text.replace("critical_score_ceiling = 50", "critical_score_ceiling = 100"))
    with pytest.raises(ContractError, match="must be positive"):
        load_policy_toml(text.replace('"IN-04" = 1', '"IN-04" = 0'))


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


def test_ensuite_ownership_limit_is_critical_policy_not_requirement_contract():
    from infrastructure.evaluation.domain import Candidate, Point2, Polygon2, Room, RoomType
    from infrastructure.evaluation.mandatory.inventory import _evaluate_ensuite_limit

    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.default.toml").read_text(encoding="utf-8"))
    bathroom = next(room for room in requirements.rooms if room.type == RoomType.ATTACHED_BATHROOM)
    requested = replace(requirements, rooms=(*requirements.rooms, replace(bathroom, id="ensuite_extra")))
    validate_requirements(requested, policy)
    polygon = Polygon2((Point2(0, 0), Point2(10, 0), Point2(10, 10), Point2(0, 10)))
    candidate = Candidate((Room("owner", RoomType.BEDROOM, polygon),
                           Room("ensuite_a", RoomType.ATTACHED_BATHROOM, polygon, "owner"),
                           Room("ensuite_b", RoomType.ATTACHED_BATHROOM, polygon, "owner")), ())
    assert _evaluate_ensuite_limit(candidate, policy)[0].status == "fail"


def test_empty_candidate_is_invalid_and_reports_every_mandatory_rule():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    result = evaluate(parse_candidate_json('{"schema_version":1,"rooms":[],"openings":[]}'), requirements, policy=policy)
    assert result.validity == "invalid"
    assert tuple(rule.rule_id for rule in result.rules) == MANDATORY
    assert result.measurements["quality_score"] is None
    assert result.foundational.status == "fail"
    assert result.critical.status == result.functional.status == "skipped"
    assert result.final_score is None


def test_hand_authored_valid_layout_needs_no_hallway():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    result = evaluate(candidate, requirements, policy=policy)
    assert result.validity == "valid", [(rule.rule_id, rule.status, rule.reason, rule.findings) for rule in result.rules]
    assert result.foundational.status == result.critical.status == "pass"
    if result.raw_functional_score is not None:
        assert result.final_score == pytest.approx(50 + 50 * result.raw_functional_score / 100)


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
    # The supplied shared-wall opening begins at a wall-run endpoint. OP-03 now
    # measures that actual zero clearance instead of assuming a centered opening.
    op03 = next(item for item in result.rules if item.rule_id == "OP-03")
    assert op03.status == "fail"
    assert op03.findings[0].actual == 0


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
    assert result.foundational.status == "pass"
    assert result.critical.status == "fail"
    assert result.functional.status == "skipped"
    assert result.raw_functional_score is None
    assert result.final_score is not None and result.final_score <= result.critical_score_ceiling
    custom_policy = load_policy_toml((ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace("critical_score_ceiling = 50", "critical_score_ceiling = 40"))
    restricted = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(outside), policy=custom_policy)
    assert restricted.critical_score_ceiling == 40
    assert restricted.final_score == pytest.approx(40 * restricted.critical_satisfaction)
    crossed = candidate_text.replace('[[60, 40], [95, 40], [95, 75], [60, 75]]', '[[60, 40], [95, 75], [95, 40], [60, 75]]')
    result = evaluate(parse_candidate_json(crossed), requirements, policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "GE-01").status == "fail"


def test_window_does_not_count_as_a_traversable_connection():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace('"kind": "door", "role": "connection", "segment": [[40, 14]', '"kind": "window", "role": "connection", "segment": [[40, 14]', 1)
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "OP-01").status == "fail"
    assert next(rule for rule in result.rules if rule.rule_id == "CI-01").status == "skipped"
    assert result.critical.status == result.functional.status == "skipped"


def test_foundational_failure_does_not_execute_critical_or_functional(monkeypatch):
    import infrastructure.evaluation.engine as engine

    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace('"kind": "door", "role": "connection", "segment": [[40, 14]', '"kind": "window", "role": "connection", "segment": [[40, 14]', 1)
    monkeypatch.setattr(engine, "_mandatory_room_sizes", lambda *args, **kwargs: pytest.fail("critical evaluator ran"))
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    assert result.foundational.status == "fail"
    assert result.critical.status == result.functional.status == "skipped"


def test_critical_failure_does_not_execute_functional(monkeypatch):
    import infrastructure.evaluation.evaluators.shape_sizing as shape_sizing

    policy, candidate_text, requirements_text = _fixture_inputs()
    outside = requirements_text.replace('"width": 200, "length": 150', '"width": 90, "length": 70')
    monkeypatch.setattr(shape_sizing, "evaluate", lambda *args, **kwargs: pytest.fail("functional evaluator ran"))
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(outside), policy=policy)
    assert result.critical.status == "fail"
    assert result.functional.status == "skipped"


def test_multiple_main_entrances_block_dependent_circulation_without_selecting_one():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace(
        '"id": "entry", "kind": "door", "role": "main_entrance", "segment": [[14, 0], [26, 0]], "rooms": ["living"]},',
        '"id": "entry", "kind": "door", "role": "main_entrance", "segment": [[14, 0], [26, 0]], "rooms": ["living"]},\n'
        '    {"id": "entry_2", "kind": "door", "role": "main_entrance", "segment": [[0, 14], [0, 26]], "rooms": ["living"]},',
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    assert next(rule for rule in result.rules if rule.rule_id == "OP-06").status == "fail"
    assert next(rule for rule in result.rules if rule.rule_id == "CI-01").status == "blocked"
    assert next(rule for rule in result.rules if rule.rule_id == "CI-02").status == "blocked"
    assert result.functional.status == "skipped"
    assert result.final_score is None


def test_canonical_registry_declares_unique_ids_and_explicit_applicability():
    from infrastructure.evaluation.engine import RULE_REGISTRY

    assert len(RULE_REGISTRY) == len(set(RULE_REGISTRY))
    from infrastructure.evaluation.rule_registry import APPLICABILITY_SCOPES
    assert all(item.id == key and item.name and item.stage in {"foundational", "critical", "functional"}
               and item.category in {"CT", "IN", "GE", "DM", "FP", "EX", "OP", "CI", "RE"}
               and item.applicability in APPLICABILITY_SCOPES and item.configuration_parameters is not None
               and item.prerequisites is not None for key, item in RULE_REGISTRY.items())


def test_grouped_window_spacing_without_group_identity_is_undetermined():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace(
        '"openings": [',
        '"openings": ['
        '{"id":"window_1","kind":"window","role":"daylight","segment":[[0,2],[0,10]],"rooms":["living"]},'
        '{"id":"window_2","kind":"window","role":"daylight","segment":[[0,12],[0,20]],"rooms":["living"]},',
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=policy)
    opening_rule = next(item for item in result.rules if item.rule_id == "OP-14")
    assert opening_rule.status == "undetermined"
    assert opening_rule.findings[0].code == "WINDOW_GROUPING_UNSPECIFIED"
    assert result.critical.status == "blocked"
    assert result.functional.status == "skipped"
    assert result.final_score is None


def test_deep_narrow_inward_recess_fails_its_measured_policy_limit():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    u_shape = Polygon([(0, 0), (100, 0), (100, 100), (60, 100), (60, 20), (40, 20), (40, 100), (0, 100)])
    result = _recess_result(u_shape, policy)
    assert result.status == "fail"
    assert result.findings[0].code == "RECESS_TOO_DEEP"


def test_private_intermediate_cannot_connect_communal_destinations():
    import json
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate = json.loads(candidate_text)
    candidate["openings"] = [item for item in candidate["openings"] if item["id"] != "living_veranda"]
    result = evaluate(parse_candidate_json(json.dumps(candidate)), parse_requirements_json(requirements_text), policy=policy)
    rules = {rule.rule_id: rule for rule in result.rules}
    assert rules["CI-02"].status == "fail"
    assert any("dining" in finding.subjects for finding in rules["CI-02"].findings)
    assert rules["CI-03"].status == "fail"
    assert rules["CI-04"].status == "fail"


def test_hallway_clearance_checks_opening_to_opening_bottleneck():
    from types import SimpleNamespace as N
    from shapely.geometry import Polygon
    from infrastructure.evaluation.spatial_analysis.hallways import analyze_hallways

    policy = load_policy_file(ROOT / "configuration.default.toml")
    point = lambda x, y: N(x=x, y=y)
    door = lambda name, x: N(id=name, rooms=("hall",), kind=N(value="door"),
                              role=N(value="connection"), segment=(point(x, 4), point(x, 16)))
    candidate = N(rooms=(N(id="hall", type=N(value="hallway")),), openings=(door("a", 0), door("b", 60)))
    broad = Polygon([(0,0), (60,0), (60,20), (0,20)])
    bottleneck = Polygon([(0,0), (25,0), (25,6), (35,6), (35,0), (60,0),
                          (60,20), (35,20), (35,14), (25,14), (25,20), (0,20)])
    assert analyze_hallways(candidate, {"hall": broad}, {"a", "b"}, policy)["hall"][0] == "pass"
    assert analyze_hallways(candidate, {"hall": bottleneck}, {"a", "b"}, policy)["hall"][0] == "fail"


def test_portal_search_finds_crossing_away_from_midpoint():
    from shapely.geometry import Polygon
    from infrastructure.evaluation.mandatory.circulation import _routing_checks

    policy, _, requirements_text = _fixture_inputs()
    candidate = parse_candidate_json('{"schema_version":1,"rooms":['
        '{"id":"a","type":"living_room","polygon":[[0,0],[20,0],[20,20],[17,20],[17,10],[0,10]]},'
        '{"id":"b","type":"kitchen","polygon":[[20,0],[40,0],[40,20],[20,20]]}],'
        '"openings":[{"id":"door","kind":"door","role":"connection",'
        '"segment":[[20,0],[20,20]],"rooms":["a","b"]}]}')
    shapes = {room.id: Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in candidate.rooms}
    _, facts = _routing_checks(candidate, parse_requirements_json(requirements_text), policy, shapes, {"door"}, {}, with_facts=True)
    assert "door" in facts["navigable_openings"]
    centers = next(iter(facts["portal_centers"].values()))
    assert centers[0][1] < 10


def test_recess_analysis_measures_single_mouth_stepped_pocket():
    from shapely.geometry import box
    from shapely.ops import unary_union
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace("max_nesting = 1", "max_nesting = 2")
    policy = load_policy_toml(text)
    footprint = box(0, 0, 100, 100).difference(unary_union((box(20, 0, 80, 20), box(30, 20, 70, 40))))
    result = _recess_result(footprint, policy)
    assert result.status == "pass"
    assert result.measurements["pockets"][0]["depth"] == 40
    assert result.measurements["pockets"][0]["area"] == 2000
