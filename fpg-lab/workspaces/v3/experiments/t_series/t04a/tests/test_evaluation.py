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
    routes = {item.requirement_id: item for item in policy.route_requirements}
    assert routes["entry_to_required_rooms"].target_cardinality == "all"
    assert routes["entry_to_required_rooms"].max_distance is None
    assert routes["bedroom_to_common_bathroom"].conditional_exemption == "owned_navigable_ensuite"
    assert routes["kitchen_to_dining"].quality_route_key == "kitchen_to_dining"
    assert routes["service_entrance_to_kitchen"].preferred_distance == 50


def test_policy_rejects_unknown_fields_and_contradictory_room_ranges():
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    with pytest.raises(ContractError, match="migrate the profile to version 3"):
        load_policy_toml(text.replace("schema_version = 3", "schema_version = 2"))
    with pytest.raises(ContractError, match="unsupported"):
        load_policy_toml(text.replace("coordinate_step = 0.01", "coordinate_step = 0.01\nunknown_tolerance = 1"))
    with pytest.raises(ContractError, match="minimum exceeds maximum"):
        load_policy_toml(text.replace("min_area = 850\nmax_area = 1100", "min_area = 1200\nmax_area = 1100", 1))
    assert load_policy_toml(text).data["evaluation"]["critical_score_ceiling"] == 50
    with pytest.raises(ContractError, match="less than 100"):
        load_policy_toml(text.replace("critical_score_ceiling = 50", "critical_score_ceiling = 100"))
    with pytest.raises(ContractError, match="must be positive"):
        load_policy_toml(text.replace('"IN-04" = 1', '"IN-04" = 0'))
    with pytest.raises(ContractError, match="redundant-opening scoring is retired"):
        load_policy_toml(text.replace('[scoring.rules."OP-10"]\nenabled = false', '[scoring.rules."OP-10"]\nenabled = true'))
    with pytest.raises(ContractError, match="source_selection is unsupported"):
        load_policy_toml(text.replace('source_selection = "entrance_owner"', "source_selection = []", 1))
    with pytest.raises(ContractError, match="kitchen-dining access is scored"):
        load_policy_toml(text.replace('[scoring.rules."RE-01"]\nenabled = false', '[scoring.rules."RE-01"]\nenabled = true'))


def test_policy_requires_dimensions_and_valid_relationship_types():
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    for field in ("min_usable_width = 24", "min_usable_length = 48", "min_usable_depth = 15", "min_usable_breadth = 15"):
        with pytest.raises(ContractError, match="missing"):
            load_policy_toml(text.replace(field, "", 1))
    with pytest.raises(ContractError, match="supported room types"):
        load_policy_toml(text.replace('compared_type = "bathroom"', 'compared_type = "unknown"', 1))
    with pytest.raises(ContractError, match="missing compared_type"):
        load_policy_toml(text.replace('compared_type = "bathroom"', "", 1))
    with pytest.raises(ContractError, match="front_prohibited_types"):
        load_policy_toml(text.replace('front_prohibited_types = ["bathroom","attached_bathroom"]', 'front_prohibited_types = ["unknown"]'))
    with pytest.raises(ContractError, match="unsupported hallway"):
        load_policy_toml(text + "\n[room_sizes.hallway]\nmin_clear_width = 10\n")
    with pytest.raises(ContractError, match="unsupported reference_span"):
        load_policy_toml(text.replace('weight = 35\npreferred_excess_turns', 'weight = 35\nreference_span = 100\npreferred_excess_turns', 1))
    with pytest.raises(ContractError, match="missing zero_length"):
        load_policy_toml(text.replace("zero_length = 160", "", 1))
    with pytest.raises(ContractError, match="missing bathroom_window"):
        load_policy_toml(text.replace("bathroom_window = 2", "", 1))
    with pytest.raises(ContractError, match="unsupported preferred_distance"):
        load_policy_toml(text.replace("preferred_spread = 0.5", "preferred_spread = 0.5\npreferred_distance = 8", 1))
    with pytest.raises(ContractError, match="destination needs destination_room_types"):
        load_policy_toml(text.replace('destination_room_types = ["kitchen"]', 'destination_room_types = []', 1))
    with pytest.raises(ContractError, match="quality relationships"):
        load_policy_toml(text.replace('preferred_detour = 1.3\nquality_route_key = "kitchen_to_dining"', ""))
    without_optional_role = text.replace('source_role = ""\n', "", 1)
    assert load_policy_toml(without_optional_role).route_requirements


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
    redundant = next(rule for rule in result.functional.results if rule.rule_id == "OP-10")
    assert redundant.status == "disabled"
    assert result.measurements["quality_contributions"]["OP-10"]["contribution"] == 0.0
    short_walls = next(rule for rule in result.functional.results if rule.rule_id == "SH-03")
    assert short_walls.status == "measured"
    assert result.measurements["quality_contributions"]["SH-03"]["effective_weight"] == 0.0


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
               and item.applicability in APPLICABILITY_SCOPES and item.required_measurements
               and item.architectural_conditions and item.result_behavior and item.scoring_behavior
               and item.configuration_parameters is not None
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


def test_critical_room_coverage_checks_each_applicable_room():
    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate_text = candidate_text.replace(
        '"id": "bedroom", "type": "bedroom", "polygon": [[60, 0], [95, 0], [95, 40], [60, 40]]',
        '"id": "bedroom", "type": "bedroom", "polygon": [[60, 0], [95, 0], [95, 40], [85, 40], [85, 25], [60, 25]]',
    )
    candidate_text = candidate_text.replace('"segment": [[70, 40], [80, 40]], "rooms": ["bedroom", "dining"]', '"segment": [[85, 40], [95, 40]], "rooms": ["bedroom", "dining"]')
    strict_policy = load_policy_toml(
        (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace(
            "minimum_usable_area_coverage = 0.55", "minimum_usable_area_coverage = 0.99"
        )
    )
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=strict_policy)
    room_dimensions = next(rule for rule in result.rules if rule.rule_id == "DM-02")
    assert room_dimensions.status == "fail"
    assert any(finding.subjects == ("bedroom",) and finding.code == "USABLE_AREA_COVERAGE_TOO_LOW"
               for finding in room_dimensions.findings)
    assert result.functional.status == "skipped"


def test_minimum_exposure_uses_longest_continuous_wall_span():
    from types import SimpleNamespace
    from infrastructure.evaluation.mandatory.exposure import evaluate_exposure

    policy, _, requirements_text = _fixture_inputs()
    requirements = parse_requirements_json(requirements_text)
    exposure = {"bedroom": SimpleNamespace(longest_span=15, total_length=30, directional=(("south", 15),))}
    results = evaluate_exposure(requirements, policy, {"bedroom": object()}, None, exposure)
    assert results["EX-01"].status == "fail"
    assert results["EX-01"].findings[0].actual == 15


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


def test_typed_route_maximum_is_enforced_per_required_target():
    policy, candidate_text, requirements_text = _fixture_inputs()
    policy_text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8").replace(
        'requirement_id = "entry_to_required_rooms"\nrule_id = "CI-01"',
        'requirement_id = "entry_to_required_rooms"\nrule_id = "CI-01"\nmax_distance = 1',
    )
    route_policy = load_policy_toml(policy_text)
    result = evaluate(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text), policy=route_policy)
    route = next(item for item in result.rules if item.rule_id == "CI-01")
    assert route.status == "fail"
    assert route.findings
    assert all(finding.rule_id == "CI-01" for finding in route.findings)


def test_typed_service_route_exports_shared_clearance_path_measurement():
    from dataclasses import replace as dc_replace
    from shapely.geometry import Polygon
    from infrastructure.evaluation.domain import Opening, OpeningKind, OpeningRole, Point2
    from infrastructure.evaluation.mandatory.circulation import _routing_checks

    policy, candidate_text, requirements_text = _fixture_inputs()
    candidate = parse_candidate_json(candidate_text)
    service = Opening("service_entry", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
                      (Point2(45, 0), Point2(53, 0)), ("kitchen",))
    candidate = dc_replace(candidate, openings=(*candidate.openings, service))
    valid = {room.id: Polygon([(float(point.x), float(point.y)) for point in room.polygon.vertices])
             for room in candidate.rooms}
    _, navigation = _routing_checks(
        candidate, parse_requirements_json(requirements_text), policy, valid,
        {opening.id for opening in candidate.openings}, {}, with_facts=True,
    )
    route = navigation["service_route_facts"]["service_entry"]
    assert route["reachable"] is True
    assert route["assurance"] == "shortest_path_in_modeled_clearance_graph"
    assert route["distance_proxy"] >= 0
    assert route["destination_room_id"] == "kitchen"
    assert route["opening_ids"] == ()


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
