"""Independent quality assessment of completed floor plans."""
from dataclasses import replace

import pytest
from shapely.geometry import box

from fpg_core.domain import (
    ExecutionMode,
    FloorPlan,
    FloorPlanGenerationSpec,
    FloorPlanOpening,
    FloorPlanRoom,
    FloorSpec,
    OpeningId,
    OpeningPurpose,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_scoring import (
    ARCHITECTURAL_RELATIONSHIP_KEY,
    ARCHITECTURAL_TRAFFIC_KEY,
    ENCLOSED_VOIDS_KEY,
    EXTERIOR_SHAPE_QUALITY_KEY,
    FUNCTIONAL_GROUP,
    GEOMETRY_INTEGRITY_KEY,
    LIVING_SPACE_QUALITY_KEY,
    ROOM_SIZE_QUALITY_KEY,
    ArchitecturalRelationshipSettings,
    ArchitecturalTrafficSettings,
    EvaluatorRule,
    ExteriorShapeQualitySettings,
    FloorPlanScoringInput,
    FloorTrafficQualitySettings,
    FloorTrafficRule,
    LivingSpaceQualitySettings,
    RoomProximityRule,
    RoomRelationshipQualitySettings,
    RoomSizeConsistencySettings,
    RoomSizeQualitySettings,
    RoomTypeConsistencyRule,
    create_default_config,
    diagnose_skipped_evaluators,
    score_floor_plan,
)


def boundary(shape):
    return Polygon(tuple(Point(x, y) for x, y in list(shape.exterior.coords)[:-1]))


def make_plan(rows):
    rooms = [FloorPlanRoom(RoomId(name), kind, name, boundary(shape))
             for name, kind, shape in rows]
    specification = FloorPlanGenerationSpec(
        FloorSpec(300, 300),
        tuple(RoomSpec(room.id, room.room_type, room.name, RoomSizeSpec(1, 300, 1, 90000))
              for room in rooms),
        (),
    )
    return FloorPlan(boundary(box(0, 0, 300, 300)), rooms), specification


def evaluate(plan, specification, key, settings):
    config = create_default_config()
    config = replace(config, critical_gates_only=True, evaluators=(
        *(rule for rule in config.evaluators
          if rule.key in (GEOMETRY_INTEGRITY_KEY, ENCLOSED_VOIDS_KEY)),
        EvaluatorRule(key, FUNCTIONAL_GROUP, settings),
    ))
    request = FloorPlanScoringInput(plan, specification, config)
    execution = score_floor_plan(request, mode=ExecutionMode.DEBUG)
    assert execution.details is not None
    row = next(row for row in execution.details.evaluator_results if row.evaluator_key == key)
    return request, execution, row


def shape_score(shape):
    plan, specification = make_plan([("living", RoomType.LIVING_ROOM, shape)])
    _, result, row = evaluate(plan, specification, EXTERIOR_SHAPE_QUALITY_KEY,
                              ExteriorShapeQualitySettings())
    assert result.result.passed_critical
    assert row.raw_score is not None
    assert result.result.total_score == pytest.approx(row.raw_score)
    assert all(r.contribution == 0 for r in result.details.evaluator_results
               if r.evaluator_key in (GEOMETRY_INTEGRITY_KEY, ENCLOSED_VOIDS_KEY))
    return row.raw_score


def test_exterior_complexity_is_gradual():
    rectangle = box(0, 0, 100, 60)
    single = rectangle.difference(box(15, 50, 35, 60))
    repeated = single.difference(box(45, 50, 65, 60))
    severe = rectangle.difference(box(45, 30, 50, 60))
    assert shape_score(rectangle) == pytest.approx(100)
    assert shape_score(single) > shape_score(repeated)
    assert 0 < shape_score(severe) < shape_score(single)


def test_void_is_a_gate_and_safe_diagnostics_remain_available():
    plan, spec = make_plan([
        ("a", RoomType.BEDROOM, box(0, 0, 40, 10)),
        ("b", RoomType.BEDROOM, box(0, 30, 40, 40)),
        ("c", RoomType.BEDROOM, box(0, 10, 10, 30)),
        ("d", RoomType.BEDROOM, box(30, 10, 40, 30)),
    ])
    request, execution, row = evaluate(plan, spec, EXTERIOR_SHAPE_QUALITY_KEY,
                                       ExteriorShapeQualitySettings())
    assert not execution.result.passed_critical
    assert execution.result.total_score == 0
    assert row.status.value == "skipped"
    diagnostic, = diagnose_skipped_evaluators(request, execution)
    assert diagnostic.status == "completed"
    assert diagnostic.evaluation is not None
    assert diagnostic.evaluation.contribution == 0


def test_bedroom_variation_is_not_an_equal_size_requirement():
    settings = RoomSizeQualitySettings(RoomSizeConsistencySettings(
        consistency_rules=(RoomTypeConsistencyRule(RoomType.BEDROOM, .5),),
        default_full_penalty_ratio_delta=1,
    ))
    def score(width):
        plan, spec = make_plan([
            ("a", RoomType.BEDROOM, box(0, 0, 20, 50)),
            ("b", RoomType.BEDROOM, box(20, 0, 20 + width, 50)),
        ])
        _, _, row = evaluate(plan, spec, ROOM_SIZE_QUALITY_KEY, settings)
        assert row.raw_score is not None
        return row.raw_score
    assert score(30) == pytest.approx(100)
    assert score(60) < score(30)


def test_room_relationship_distance_is_not_an_automatic_failure_at_three_metres():
    plan, spec = make_plan([
        ("kitchen", RoomType.KITCHEN, box(0, 0, 20, 20)),
        ("dining", RoomType.DINING_ROOM, box(50, 0, 70, 20)),
    ])
    settings = ArchitecturalRelationshipSettings(RoomRelationshipQualitySettings(
        proximity_rules=(RoomProximityRule(
            rule_id="kitchen_dining", source_type=RoomType.KITCHEN, target_type=RoomType.DINING_ROOM,
            preferred_maximum_distance=10, zero_score_distance=75,
        ),),
    ))
    _, execution, row = evaluate(plan, spec, ARCHITECTURAL_RELATIONSHIP_KEY, settings)
    assert execution.result.passed_critical
    assert row.raw_score is not None and 0 < row.raw_score < 100


def traffic_score(middle_type, connected=True):
    plan, spec = make_plan([
        ("source", RoomType.LIVING_ROOM, box(0, 0, 20, 20)),
        ("middle", middle_type, box(20, 0, 40, 20)),
        ("target", RoomType.KITCHEN, box(40, 0, 60, 20)),
    ])
    if connected:
        for x, a, b in ((20, "source", "middle"), (40, "middle", "target")):
            plan.openings.append(FloorPlanOpening(
                OpeningId(str(x)), OpeningType.DOOR, OpeningPurpose.ROOM_CONNECTION,
                Point(x, 5), Point(x, 15), (RoomId(a), RoomId(b)),
            ))
    settings = ArchitecturalTrafficSettings(FloorTrafficQualitySettings(
        route_rules=(FloorTrafficRule(
            rule_id="living_kitchen", source_type=RoomType.LIVING_ROOM, target_type=RoomType.KITCHEN,
            preferred_maximum_distance=100, zero_score_distance=200,
        ),),
    ))
    _, _, row = evaluate(plan, spec, ARCHITECTURAL_TRAFFIC_KEY, settings)
    return row


def test_traffic_penalizes_private_transit_not_hallway_coverage():
    hallway = traffic_score(RoomType.HALLWAY)
    bedroom = traffic_score(RoomType.BEDROOM)
    blocked = traffic_score(RoomType.HALLWAY, connected=False)
    assert hallway.raw_score is not None and bedroom.raw_score is not None
    assert hallway.raw_score > bedroom.raw_score > 0
    assert blocked.raw_score == 0
    payload = bedroom.visualization_payload
    assert isinstance(payload, dict)
    assert payload["heatmap"]["cells"]
    assert payload["rules"][0]["routes"][0]["private_transit_ids"] == ["middle"]
    assert next(room for room in payload["rooms"] if room["room_id"] == "middle")["private_transit_ratio"] > 0


def test_living_share_penalizes_both_extremes():
    def score(width):
        plan, spec = make_plan([
            ("living", RoomType.LIVING_ROOM, box(0, 0, width, 100)),
            ("bedroom", RoomType.BEDROOM, box(width, 0, 100, 100)),
        ])
        _, _, row = evaluate(plan, spec, LIVING_SPACE_QUALITY_KEY, LivingSpaceQualitySettings())
        assert row.raw_score is not None
        return row.raw_score
    assert score(20) == pytest.approx(100)
    assert score(5) < 100
    assert score(75) < 100
