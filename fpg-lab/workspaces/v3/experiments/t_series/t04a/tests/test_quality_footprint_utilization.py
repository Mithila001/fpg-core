from decimal import Decimal
from math import isclose
from pathlib import Path

from infrastructure.evaluation import (
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
)
from infrastructure.evaluation.domain import Candidate, Point2, Polygon2, Room, RoomType
from infrastructure.evaluation.evaluators.footprint_utilization import evaluate

ROOT = Path(__file__).resolve().parents[1]


def _inputs(candidate_path="valid_no_hallway.candidate.json"):
    policy = load_policy_file(ROOT / "configuration.default.toml")
    candidate = parse_candidate_json((ROOT / "fixtures" / candidate_path).read_text(encoding="utf-8"))
    requirements = parse_requirements_json((ROOT / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8"))
    return candidate, requirements, policy


def test_fp03_and_fp04_measure_actual_footprint_and_allow_rectangular_envelope():
    candidate, requirements, policy = _inputs()
    results = {result.rule_id: result for result in evaluate(candidate, requirements, policy)}
    assert results["FP-03"].status == "measured"
    assert results["FP-03"].measurements["turn_count"] == 4
    assert isclose(results["FP-04"].measurements["perimeter_ratio_to_equal_area_reference_rectangle"], 1)


def test_ut02_does_not_penalize_valid_plan_without_hallway_and_ut03_excludes_veranda():
    candidate, requirements, policy = _inputs()
    results = {result.rule_id: result for result in evaluate(candidate, requirements, policy)}
    assert results["UT-02"].status == "not_applicable"
    assert results["UT-02"].raw_score is None
    assert results["UT-03"].measurements["indoor_allocated_area"] == 40 * 40 + 20 * 40 + 35 * 40 + 20 * 35 + 35 * 35


def test_ut02_uses_total_configured_indoor_area_as_its_denominator():
    candidate, requirements, policy = _inputs()
    hallway = Room(
        "hallway", RoomType.HALLWAY,
        Polygon2(tuple(Point2(Decimal(x), Decimal(y)) for x, y in ((95, 0), (105, 0), (105, 10), (95, 10)))),
    )
    candidate = Candidate((*candidate.rooms, hallway), candidate.openings)
    results = {result.rule_id: result for result in evaluate(candidate, requirements, policy)}
    measurement = results["UT-02"].measurements
    assert measurement["hallway_area"] == 100
    assert measurement["relevant_indoor_allocated_area"] == 5825
    assert isclose(measurement["hallway_to_indoor_ratio"], 100 / 5825)


def test_fp05_returns_full_score_when_complete_analysis_finds_no_pockets():
    candidate, requirements, policy = _inputs()
    result = next(result for result in evaluate(candidate, requirements, policy) if result.rule_id == "FP-05")
    assert result.status == "measured"
    assert result.raw_score == 100
    assert result.measurements["weighted_pocket_share"] == 0


def test_fp05_reuses_mandatory_recess_analysis_for_measured_pocket():
    candidate, requirements, policy = _inputs()

    def room(room_id, room_type, coords):
        polygon = Polygon2(tuple(Point2(Decimal(x), Decimal(y)) for x, y in coords))
        return Room(room_id, room_type, polygon)

    u_shape = Candidate((
        room("base", RoomType.LIVING_ROOM, ((0, 0), (100, 0), (100, 20), (0, 20))),
        room("left", RoomType.KITCHEN, ((0, 20), (20, 20), (20, 70), (0, 70))),
        room("right", RoomType.BEDROOM, ((80, 20), (100, 20), (100, 70), (80, 70))),
    ), ())
    result = next(result for result in evaluate(u_shape, requirements, policy) if result.rule_id == "FP-05")
    assert result.status == "measured"
    assert len(result.measurements["pockets"]) == 1
    assert result.measurements["pockets"][0]["depth_to_width_ratio"] == 50 / 60
    assert result.raw_score < 100


def test_l_shaped_footprint_is_measured_from_actual_union_without_bbox_assumption():
    candidate, requirements, policy = _inputs()
    living = candidate.rooms[0]
    l_room = Room(
        living.id,
        living.type,
        Polygon2(tuple(Point2(Decimal(x), Decimal(y)) for x, y in ((0, 0), (40, 0), (40, 20), (20, 20), (20, 40), (0, 40)))),
    )
    changed = Candidate((l_room, *candidate.rooms[1:]), candidate.openings)
    result = {item.rule_id: item for item in evaluate(changed, requirements, policy)}["FP-04"]
    assert result.status == "measured"
    assert result.measurements["occupied_area"] == 6725
    assert result.measurements["perimeter_ratio_to_equal_area_reference_rectangle"] > 1
