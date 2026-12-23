"""Focused regression checks for trial-only Phase 1 policies."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from shapely.geometry import Point, box

from fpg_core.candidate_scoring import (
    EvaluationStatus, EvaluatorCategory, EvaluatorExecutionResult, EvaluatorKey,
    EvaluatorRule, ExteriorClearanceRule, ScoringContext, ScoringResult,
)
from fpg_core.domain import ExecutionMode, LandSide, RoomType

from fpg_lab.foundation.core_integration.config_codec import CoreConfigCodec
from fpg_lab.experiments.t_series.t01a.group_purity import TrialFunctionalGroupPurityEvaluator
from fpg_lab.experiments.t_series.t01a.scoring import (
    TrialExteriorClearanceEvaluator, TrialSpatialOccupancyEvaluator, separate_scores,
)
from fpg_lab.experiments.t_series.t01a.trial_profile import read_profile, split_profile


def test_trial_profile_validates_without_shared_extensions():
    profile = read_profile()
    before = deepcopy(profile)
    core, extras = split_profile(profile)
    assert profile == before
    resolved = CoreConfigCodec().validate_for_flow(core, "t01a").config
    rules = {str(rule.key): rule for rule in resolved.candidate_scoring.evaluator_rules}
    assert rules["exterior_clearance"].category is EvaluatorCategory.CRITICAL
    assert rules["exterior_clearance"].minimum_score == 100
    assert extras["spatial_occupancy"]["scaling_exempt_room_types"] == ["hallway"]
    assert extras["functional_group_purity"]["groups"][1]["room_types"] == [
        "kitchen", "dining_room", "living_room"
    ]
    occupancy = next(r for r in profile["candidate_scoring"]["evaluator_rules"]
                     if r["key"] == "spatial_occupancy")
    occupancy["settings"]["footprint_area_scale"] = 0
    with pytest.raises(ValueError, match="footprint_area_scale"):
        split_profile(profile)


def test_critical_failure_cannot_be_compensated():
    critical = EvaluatorRule(EvaluatorKey("clearance"), EvaluatorCategory.CRITICAL, minimum_score=100)
    other = EvaluatorRule(EvaluatorKey("other"), EvaluatorCategory.CRITICAL, minimum_score=100)
    functional = EvaluatorRule(EvaluatorKey("quality"), EvaluatorCategory.QUALITY)

    def item(rule, score):
        return EvaluatorExecutionResult(rule.key, EvaluatorCategory.QUALITY,
                                        EvaluationStatus.COMPLETED, score, 1, 0, 0)

    result = ScoringResult(0, True, False, None, (item(critical, 50), item(other, 100), item(functional, 95)), ())
    split = separate_scores(result, (critical, other, functional))
    assert split.critical_score == 75
    assert split.functional_score == 95
    assert split.total_score == 95
    assert not split.passed_critical_checks
    assert not split.stopped_early
    assert split.evaluator_results[0].passed_threshold is False
    passed = separate_scores(replace(result, evaluator_results=(
        item(critical, 100), item(other, 100), item(functional, 95)
    )), (critical, other, functional))
    assert passed.passed_critical_checks and passed.critical_score == 100


def test_occupancy_scale_is_local_and_hallway_exempt():
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class Footprint:
        point: object
        radius: float
        allocated_area: float

    footprints = {
        "bed": Footprint(SimpleNamespace(x=5, y=5, room_type=RoomType.BEDROOM,
            source_room_id="bed", hint_index=1), 4, 50),
        "hall": Footprint(SimpleNamespace(x=10, y=5, room_type=RoomType.HALLWAY,
            source_room_id="hall", hint_index=1), 2, 12),
    }
    circles = {key: Point(f.point.x, f.point.y).buffer(f.radius) for key, f in footprints.items()}
    context = ScoringContext(None, {"footprints": footprints, "circles": circles,
                                    "floor_geometry": box(0, 0, 20, 20)}, ExecutionMode.DEBUG)
    score = TrialSpatialOccupancyEvaluator().evaluate(context, {
        "footprint_area_scale": 0.25, "scaling_exempt_room_types": ["hallway"],
    })
    rows = {r["room_id"]: r for r in score.details["rooms"]}
    assert rows["bed"]["radius"] == 2
    assert rows["hall"]["radius"] == 2
    assert score.score == 100
    assert context.derived["footprints"]["bed"].radius == 4


def geometry_context(rooms, *, mode=ExecutionMode.DEBUG):
    points = tuple(SimpleNamespace(room_id=name, source_room_id=name,
                                   room_type=kind, x=x, y=y)
                   for name, kind, x, y, _ in rooms)
    footprints = {p.room_id: SimpleNamespace(point=p, radius=row[-1])
                  for p, row in zip(points, rooms, strict=True)}
    circles = {key: Point(f.point.x, f.point.y).buffer(f.radius)
               for key, f in footprints.items()}
    return ScoringContext(
        SimpleNamespace(specification=SimpleNamespace(room_relations=())),
        {"evaluation_data": SimpleNamespace(points=points, floor_width=100, floor_length=100),
         "footprints": footprints, "circles": circles},
        mode,
    )


def test_clearance_strict_failure_and_rear_alternative():
    rules = (
        ExteriorClearanceRule((RoomType.GARAGE,), 1, 20, LandSide.FRONT),
        ExteriorClearanceRule((RoomType.VERANDA,), 1, 20, LandSide.FRONT),
        ExteriorClearanceRule((RoomType.KITCHEN, RoomType.HALLWAY), 1, 20, LandSide.BACK),
    )
    rooms = [
        ("garage", RoomType.GARAGE, 20, 50, 10),
        ("blocker", RoomType.BEDROOM, 15, 20, 5),
        ("veranda", RoomType.VERANDA, 40, 15, 5),
        ("kitchen", RoomType.KITCHEN, 60, 40, 5),
        ("rear_blocker", RoomType.BEDROOM, 60, 70, 5),
        ("hallway", RoomType.HALLWAY, 85, 40, 3),
    ]
    evaluator = TrialExteriorClearanceEvaluator()
    result = evaluator.evaluate(geometry_context(rooms, mode=ExecutionMode.PRODUCTION),
                                {"rules": rules})
    assert result.score == pytest.approx(250 / 3)
    assert result.details is None
    assert len(result.findings) == 3
    assert "(failed)" in result.findings[0].message
    assert "(passed)" in result.findings[2].message
    rooms[1] = ("blocker", RoomType.BEDROOM, 5, 20, 3)
    passed = evaluator.evaluate(geometry_context(rooms), {"rules": rules})
    assert passed.score == 100
    rear = passed.details["rules"][2]
    assert rear["selected_room_ids"] == ["hallway"]
    assert rear["score"] == 100


def test_group_acceptance_and_optional_dining():
    context = geometry_context([
        ("kitchen", RoomType.KITCHEN, 20, 50, 5),
        ("living", RoomType.LIVING_ROOM, 35, 50, 5),
        ("bathroom", RoomType.BATHROOM, 27, 50, 3),
        ("hallway", RoomType.HALLWAY, 30, 50, 2),
    ])
    evaluator = TrialFunctionalGroupPurityEvaluator()
    group = {"name": "daily_living",
             "room_types": ["kitchen", "dining_room", "living_room"],
             "acceptable_room_types": ["bathroom", "hallway", "garage"]}
    result = evaluator.evaluate(context, {"groups": [group]})
    assert result.score == 100
    assert len(result.details["groups"][0]["members"]) == 2
    group["acceptable_room_types"] = ["hallway"]
    result = evaluator.evaluate(context, {"groups": [group]})
    assert result.score == 75
    assert [i["room_id"] for i in result.details["groups"][0]["intrusions"]] == ["bathroom"]
    group["room_types"] = ["dining_room", "kitchen"]
    assert evaluator.evaluate(context, {"groups": [group]}).status is EvaluationStatus.NOT_APPLICABLE
