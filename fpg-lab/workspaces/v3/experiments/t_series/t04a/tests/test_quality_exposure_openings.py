from dataclasses import replace
from pathlib import Path

from infrastructure.evaluation.contracts import parse_candidate_json, parse_requirements_json
from infrastructure.evaluation.domain import Opening, OpeningKind, OpeningRole, Point2
from infrastructure.evaluation.evaluators.exposure_openings import evaluate
from infrastructure.evaluation.policy import load_policy_file, load_policy_toml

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
