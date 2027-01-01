from dataclasses import replace
from pathlib import Path

from infrastructure.evaluation.contracts import parse_candidate_json, parse_requirements_json
from infrastructure.evaluation.domain import Opening, OpeningKind, OpeningRole, Point2
from infrastructure.evaluation.evaluators.exposure_openings import evaluate
from infrastructure.evaluation.policy import load_policy_file, load_policy_toml
from infrastructure.evaluation.mandatory.openings import _opening_checks
from infrastructure.evaluation.spatial_analysis.opening_geometry import analyze_openings, resolve_opening_policy
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]


def _inputs():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return candidate, requirements, policy


def _by_id(candidate, requirements, policy):
    return {result.rule_id: result for result in evaluate(candidate, requirements, policy)}


def test_exterior_placement_rules_use_actual_occupied_geometry_and_are_finite():
    candidate, requirements, policy = _inputs()
    results = _by_id(candidate, requirements, policy)
    assert results["EX-03"].status == "measured"
    assert results["EX-03"].raw_score == 0
    assert results["PL-01"].raw_score is not None
    assert results["PL-02"].status == "measured"
    assert results["EX-04"].status == "measured"
    assert results["EX-05"].status == "measured"
    assert all(result.raw_score is None or 0 <= result.raw_score <= 100 for result in results.values())


def test_rear_half_placement_score_increases_when_kitchen_is_rearward():
    candidate, requirements, policy = _inputs()
    current = _by_id(candidate, requirements, policy)["PL-02"].raw_score
    moved_rooms = tuple(
        replace(room, polygon=type(room.polygon)(tuple(Point2(p.x, p.y + 35) for p in room.polygon.vertices)))
        if room.id == "kitchen" else room
        for room in candidate.rooms
    )
    moved = _by_id(replace(candidate, rooms=moved_rooms), requirements, policy)["PL-02"].raw_score
    assert moved > current


def test_window_width_and_position_are_measured_from_valid_supplied_opening():
    candidate, requirements, policy = _inputs()
    window = Opening(
        "dining_window", OpeningKind.WINDOW, OpeningRole.DAYLIGHT,
        (Point2(65, 75), Point2(81, 75)), ("dining",),
    )
    results = _by_id(replace(candidate, openings=candidate.openings + (window,)), requirements, policy)
    assert results["OP-08"].status == "measured"
    dining = next(row for row in results["OP-08"].measurements["rooms"] if row["room_id"] == "dining")
    assert dining["valid_window_width"] == 16
    assert results["OP-09"].status == "measured"


def test_op10_is_retired_and_op11_scores_public_passage():
    candidate, requirements, policy = _inputs()
    results = _by_id(candidate, requirements, policy)
    assert results["OP-10"].status == "disabled"
    assert results["OP-10"].raw_score is None
    passage = Opening(
        "living_kitchen_passage", OpeningKind.PASSAGE, OpeningRole.CONNECTION,
        (Point2(40, 10), Point2(40, 25)), ("living", "kitchen"),
    )
    without_old = tuple(o for o in candidate.openings if o.id != "living_kitchen")
    results = _by_id(replace(candidate, openings=without_old + (passage,)), requirements, policy)
    assert results["OP-11"].raw_score == 100


def test_op10_does_not_score_same_pair_openings_when_distinct_function_is_unproven():
    candidate, requirements, policy = _inputs()
    duplicate = Opening(
        "living_kitchen_second", OpeningKind.DOOR, OpeningRole.CONNECTION,
        (Point2(40, 25), Point2(40, 35)), ("kitchen", "living"),
    )
    result = _by_id(replace(candidate, openings=candidate.openings + (duplicate,)), requirements, policy)["OP-10"]
    assert result.status == "disabled"
    assert result.raw_score is None


def test_main_entry_orientation_rewards_front_approach_and_missing_optional_types_are_na():
    candidate, requirements, policy = _inputs()
    results = _by_id(candidate, requirements, policy)
    assert results["OP-12"].raw_score == 100
    assert results["PL-02"].applicability == "applicable"
    empty = parse_candidate_json('{"schema_version":1,"rooms":[],"openings":[]}')
    empty_results = _by_id(empty, requirements, policy)
    assert empty_results["EX-03"].status == "not_applicable"
    assert empty_results["PL-02"].status == "not_applicable"
    assert empty_results["OP-12"].status == "blocked"


def test_disabled_quality_rule_is_reported_without_a_measurement():
    candidate, requirements, _ = _inputs()
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy = load_policy_toml(text.replace('[scoring.rules."EX-03"]\nenabled = true', '[scoring.rules."EX-03"]\nenabled = false', 1))
    result = _by_id(candidate, requirements, policy)["EX-03"]
    assert result.status == "disabled"
    assert result.applicability == "disabled"
    assert result.raw_score is None
    assert not result.measurements


def test_ci09_service_entry_consumes_shared_clearance_route_facts():
    candidate, requirements, policy = _inputs()
    service = Opening(
        "service", OpeningKind.DOOR, OpeningRole.SECONDARY_ENTRANCE,
        (Point2(95, 10), Point2(95, 22)), ("bedroom",),
    )
    candidate = replace(candidate, openings=candidate.openings + (service,))
    from infrastructure.evaluation.engine import evaluate as evaluate_candidate

    result = evaluate_candidate(candidate, requirements, policy=policy)
    by_id = {item.rule_id: item for item in result.functional.results}
    assert by_id["OP-12"].status == "measured"
    assert by_id["CI-09"].status == "measured"
    assert by_id["CI-09"].measurements["routes"][0]["route_assurance"] == "shortest_path_in_modeled_clearance_graph"


def test_passage_policy_applies_width_limits_and_exact_zero_clearance_passes():
    candidate, requirements, policy = _inputs()
    room_by_id = {room.id: room for room in candidate.rooms}
    passage = replace(candidate.openings[2], kind=OpeningKind.PASSAGE)
    assert resolve_opening_policy(passage, room_by_id, policy)["min_width"] == 9
    assert resolve_opening_policy(passage, room_by_id, policy)["max_width"] == 25
    shapes = {room.id: Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in candidate.rooms}
    for width, expected in ((8, "fail"), (26, "fail")):
        start = 20 - width / 2
        changed = replace(passage, segment=(Point2(40, start), Point2(40, start + width)))
        current = replace(candidate, openings=tuple(changed if item.id == passage.id else item for item in candidate.openings))
        result = {item.rule_id: item for item in _opening_checks(current, requirements, policy, shapes, stage="critical")[0]}["OP-03"]
        assert result.status == expected
        assert any(item.code == "OPENING_WIDTH_OUT_OF_RANGE" for item in result.findings)
    exact = replace(passage, segment=(Point2(40, 0), Point2(40, 9)))
    current = replace(candidate, openings=tuple(exact if item.id == passage.id else item for item in candidate.openings))
    result = {item.rule_id: item for item in _opening_checks(current, requirements, policy, shapes, stage="critical")[0]}["OP-03"]
    assert result.status == "pass"


def test_missing_owner_wall_run_is_inconclusive_instead_of_accepted():
    candidate, requirements, policy = _inputs()
    passage = replace(candidate.openings[2], kind=OpeningKind.PASSAGE)
    current = replace(candidate, openings=tuple(passage if item.id == passage.id else item for item in candidate.openings))
    shapes = {room.id: Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in candidate.rooms}
    partial = analyze_openings(current, {"living": shapes["living"]}, {passage.id})
    result = {item.rule_id: item for item in _opening_checks(current, requirements, policy, shapes, stage="critical", opening_analysis=partial)[0]}["OP-03"]
    assert result.status == "undetermined"
    assert result.measurements["analysis_complete"] is False
    assert any(item.code == "OPENING_OWNER_WALL_MEASUREMENT_INCOMPLETE" for item in result.findings)


def test_optional_prohibited_daylight_and_ineligible_vehicle_access_fail_op07():
    candidate, requirements, _ = _inputs()
    text = (ROOT / "configuration.default.toml").read_text(encoding="utf-8")
    policy = load_policy_toml(text.replace("allow_living_veranda_interface = true", "allow_living_veranda_interface = false"))
    daylight = Opening("interface_window", OpeningKind.WINDOW, OpeningRole.DAYLIGHT,
                       (Point2(25, 40), Point2(35, 40)), ("living", "veranda"))
    vehicle = Opening("wrong_vehicle", OpeningKind.DOOR, OpeningRole.VEHICLE_ACCESS,
                      (Point2(5, 0), Point2(29, 0)), ("living",))
    shapes = {room.id: Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices]) for room in candidate.rooms}
    for opening, code in ((daylight, "DAYLIGHT_INTERFACE_NOT_ALLOWED"), (vehicle, "VEHICLE_ACCESS_NOT_GARAGE")):
        current = replace(candidate, openings=candidate.openings + (opening,))
        result = {item.rule_id: item for item in _opening_checks(current, requirements, policy, shapes, stage="critical")[0]}["OP-07"]
        assert result.status == "fail"
        assert any(item.code == code for item in result.findings)
