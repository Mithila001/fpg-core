"""Independent quality assessment of completed floor plans."""
from dataclasses import replace

import pytest
from shapely.geometry import box

from fpg_core.domain import (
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
    CRITICAL_GROUP,
    ENCLOSED_VOIDS_KEY,
    EXTERIOR_EXPOSURE_COMPLIANCE_KEY,
    EXTERIOR_SHAPE_QUALITY_KEY,
    FUNCTIONAL_GROUP,
    GEOMETRY_INTEGRITY_KEY,
    LIVING_SPACE_QUALITY_KEY,
    PRIVATE_ZONE_QUALITY_KEY,
    ROOM_PLACEMENT_QUALITY_KEY,
    ROOM_SIZE_QUALITY_KEY,
    ArchitecturalRelationshipSettings,
    ArchitecturalTrafficSettings,
    EvaluatorRule,
    ExteriorExposureComplianceSettings,
    ExteriorShapeQualitySettings,
    FloorPlanScoringRequest,
    FloorTrafficQualitySettings,
    FloorTrafficRule,
    LivingSpaceQualitySettings,
    PrivateZoneQualitySettings,
    RoomPlacementQualitySettings,
    RoomProximityRule,
    RoomRelationshipQualitySettings,
    RoomSizeConsistencySettings,
    RoomSizeQualitySettings,
    RoomTypeConsistencyRule,
    create_default_config,
    diagnose_skipped_evaluators,
    score_floor_plan,
)
from fpg_core.geometry_analysis import WalkingNavigation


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
    request = FloorPlanScoringRequest(plan, specification)
    execution = score_floor_plan(request, config=config, include_details=True)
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
    diagnostic, = diagnose_skipped_evaluators(
        request, execution, config=create_default_config()
    )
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


def connect(plan, a, b, start, end):
    plan.openings.append(FloorPlanOpening(
        OpeningId(f"{a}-{b}"), OpeningType.DOOR, OpeningPurpose.ROOM_CONNECTION,
        Point(*start), Point(*end), (RoomId(a), RoomId(b)),
    ))


def expanded_traffic_settings():
    return ArchitecturalTrafficSettings(
        FloorTrafficQualitySettings(route_rules=tuple(
            FloorTrafficRule(rule_id=name, source_type=source, target_type=target,
                             preferred_maximum_distance=100, zero_score_distance=200)
            for name, source, target in (
                ("living_bedroom", RoomType.LIVING_ROOM, RoomType.BEDROOM),
                ("bedroom_bedroom", RoomType.BEDROOM, RoomType.BEDROOM),
                ("bedroom_bathroom", RoomType.BEDROOM, RoomType.BATHROOM),
            )
        )), route_weight=100, interference_weight=0, complete_bedroom_routes=True,
    )


def test_all_bedroom_pairs_and_ensuite_exclusion():
    plan, spec = make_plan([
        ("ensuite", RoomType.ATTACHED_BATHROOM, box(0, 0, 20, 20)),
        ("a", RoomType.BEDROOM, box(20, 0, 40, 20)),
        ("b", RoomType.BEDROOM, box(40, 0, 60, 20)),
        ("c", RoomType.BEDROOM, box(60, 0, 80, 20)),
        ("living", RoomType.LIVING_ROOM, box(80, 0, 100, 20)),
        ("bath1", RoomType.BATHROOM, box(100, 0, 120, 20)),
        ("bath2", RoomType.BATHROOM, box(120, 0, 140, 20)),
        ("hall", RoomType.HALLWAY, box(20, 20, 140, 35)),
    ])
    plan.rooms[0].parent_room_id = RoomId("a")
    connect(plan, "ensuite", "a", (20, 5), (20, 15))
    for i, name in enumerate(("a", "b", "c", "living", "bath1", "bath2")):
        x = 20 + i * 20
        connect(plan, name, "hall", (x + 5, 20), (x + 15, 20))
    _, _, traffic = evaluate(plan, spec, ARCHITECTURAL_TRAFFIC_KEY, expanded_traffic_settings())
    assert isinstance(traffic.visualization_payload, dict)
    rules = {r["rule"].rule_id: r["routes"] for r in traffic.visualization_payload["rules"]}
    assert {r["destination_id"] for r in rules["living_bedroom"]} == {"a", "b", "c"}
    assert {(r["source_id"], r["destination_id"]) for r in rules["bedroom_bedroom"]} == {
        ("a", "b"), ("a", "c"), ("b", "c"),
    }
    assert {r["source_id"] for r in rules["bedroom_bathroom"]} == {"b", "c"}
    assert all(r["destination_id"] == "bath1" for r in rules["bedroom_bathroom"])
    _, _, privacy = evaluate(plan, spec, PRIVATE_ZONE_QUALITY_KEY, PrivateZoneQualitySettings())
    assert privacy.raw_score == pytest.approx(100)
    assert isinstance(privacy.visualization_payload, dict)
    routes = privacy.visualization_payload["routes"]
    assert len(routes) == 5
    assert {r["source_id"] for r in routes if r["rule_id"] == "bedroom_bathroom"} == {"b", "c"}


def test_privacy_uses_longer_hallway_route_instead_of_living_room():
    plan, spec = make_plan([
        ("a", RoomType.BEDROOM, box(0, 0, 20, 20)),
        ("living", RoomType.LIVING_ROOM, box(20, 0, 40, 20)),
        ("b", RoomType.BEDROOM, box(40, 0, 60, 20)),
        ("hall", RoomType.HALLWAY, box(0, 20, 60, 35)),
    ])
    connect(plan, "a", "living", (20, 5), (20, 15))
    connect(plan, "living", "b", (40, 5), (40, 15))
    connect(plan, "a", "hall", (5, 20), (15, 20))
    connect(plan, "b", "hall", (45, 20), (55, 20))
    navigation = WalkingNavigation(plan)
    shortest = navigation.route("a", "b")
    assert "living" in navigation.traversed_room_ids(shortest)
    _, _, privacy = evaluate(plan, spec, PRIVATE_ZONE_QUALITY_KEY, PrivateZoneQualitySettings())
    assert privacy.raw_score == 100
    assert isinstance(privacy.visualization_payload, dict)
    route, = privacy.visualization_payload["routes"]
    assert shortest.distance is not None and route["distance"] > shortest.distance
    assert {r["room_id"] for r in route["intermediate_rooms"]} == {"hall"}


def test_bathroom_destination_depends_on_evaluator_objective():
    plan, spec = make_plan([
        ("a", RoomType.BEDROOM, box(0, 0, 20, 20)),
        ("living", RoomType.LIVING_ROOM, box(20, 0, 40, 20)),
        ("near", RoomType.BATHROOM, box(40, 0, 60, 20)),
        ("hall", RoomType.HALLWAY, box(0, 20, 60, 35)),
        ("private", RoomType.BATHROOM, box(40, 35, 60, 55)),
    ])
    connect(plan, "a", "living", (20, 5), (20, 15))
    connect(plan, "living", "near", (40, 5), (40, 15))
    connect(plan, "a", "hall", (5, 20), (15, 20))
    connect(plan, "hall", "private", (45, 35), (55, 35))
    _, _, traffic = evaluate(plan, spec, ARCHITECTURAL_TRAFFIC_KEY, expanded_traffic_settings())
    assert isinstance(traffic.visualization_payload, dict)
    bathroom_rule = next(r for r in traffic.visualization_payload["rules"]
                         if r["rule"].rule_id == "bedroom_bathroom")
    assert bathroom_rule["routes"][0]["destination_id"] == "near"
    _, _, privacy = evaluate(plan, spec, PRIVATE_ZONE_QUALITY_KEY, PrivateZoneQualitySettings())
    assert isinstance(privacy.visualization_payload, dict)
    route, = privacy.visualization_payload["routes"]
    assert route["destination_id"] == "private"
    assert route["score"] == 100


@pytest.mark.parametrize(("middle", "score"), [
    ((RoomType.HALLWAY,), 100),
    ((RoomType.DINING_ROOM, RoomType.LIVING_ROOM), 55),
    ((RoomType.KITCHEN,), 65),
    ((RoomType.VERANDA,), 0),
    ((RoomType.KITCHEN, RoomType.KITCHEN, RoomType.KITCHEN), 0),
])
def test_cumulative_private_zone_penalties(middle, score):
    types = (RoomType.BEDROOM, *middle, RoomType.BEDROOM)
    plan, spec = make_plan([
        (str(i), kind, box(i * 20, 0, (i + 1) * 20, 20))
        for i, kind in enumerate(types)
    ])
    for i in range(1, len(types)):
        connect(plan, str(i - 1), str(i), (i * 20, 5), (i * 20, 15))
    _, _, privacy = evaluate(plan, spec, PRIVATE_ZONE_QUALITY_KEY, PrivateZoneQualitySettings())
    assert privacy.raw_score == pytest.approx(score)


def test_unreachable_private_trip_is_zero():
    plan, spec = make_plan([
        ("a", RoomType.BEDROOM, box(0, 0, 20, 20)),
        ("b", RoomType.BEDROOM, box(20, 0, 40, 20)),
    ])
    _, _, row = evaluate(plan, spec, PRIVATE_ZONE_QUALITY_KEY, PrivateZoneQualitySettings())
    assert row.raw_score == 0
    assert isinstance(row.visualization_payload, dict)
    assert row.visualization_payload["routes"][0]["distance"] is None


def score_exposure(plan, spec, settings=None):
    config = create_default_config()
    config = replace(config, critical_gates_only=True, evaluators=(
        *(rule for rule in config.evaluators
          if rule.key in (GEOMETRY_INTEGRITY_KEY, ENCLOSED_VOIDS_KEY)),
        EvaluatorRule(EXTERIOR_EXPOSURE_COMPLIANCE_KEY, CRITICAL_GROUP,
                      settings or ExteriorExposureComplianceSettings(), minimum_score=100),
        EvaluatorRule(ROOM_PLACEMENT_QUALITY_KEY, FUNCTIONAL_GROUP, RoomPlacementQualitySettings()),
    ))
    result = score_floor_plan(
        FloorPlanScoringRequest(plan, spec), config=config, include_details=True
    )
    assert result.details is not None
    row = next(r for r in result.details.evaluator_results
               if r.evaluator_key == EXTERIOR_EXPOSURE_COMPLIANCE_KEY)
    assert isinstance(row.visualization_payload, dict)
    return result, {c["id"]: c for c in row.visualization_payload["checks"]}


@pytest.mark.parametrize("kind", [RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM])
def test_recessed_front_bathroom_is_critical_failure(kind):
    # The bathroom is 10 units behind the frontmost wall, but its front wall
    # is unobstructed. Its side exposure independently meets the minimum.
    plan, spec = make_plan([
        ("living", RoomType.LIVING_ROOM, box(0, 0, 30, 30)),
        ("bath", kind, box(30, 10, 45, 30)),
        ("kitchen", RoomType.KITCHEN, box(0, 30, 45, 50)),
    ])
    result, checks = score_exposure(plan, spec)
    assert checks["bathroom_exposure"]["passed"]
    assert not checks["bathroom_front_exposure"]["passed"]
    assert checks["bathroom_front_exposure"]["rooms"][0]["actual"] == pytest.approx(15)
    assert not result.result.passed_critical
    assert result.result.total_score == 0


def test_shielded_bathroom_is_not_front_exposed():
    plan, spec = make_plan([
        ("living", RoomType.LIVING_ROOM, box(0, 0, 45, 10)),
        ("other", RoomType.DINING_ROOM, box(0, 10, 30, 30)),
        ("bath", RoomType.BATHROOM, box(30, 10, 45, 30)),
        ("kitchen", RoomType.KITCHEN, box(0, 30, 45, 50)),
    ])
    result, checks = score_exposure(plan, spec)
    assert checks["bathroom_exposure"]["passed"]
    assert checks["bathroom_front_exposure"]["passed"]
    assert result.result.passed_critical


def test_back_exposure_is_any_kitchen_or_hallway():
    plan, spec = make_plan([
        ("kitchen", RoomType.KITCHEN, box(0, 0, 30, 20)),
        ("hall", RoomType.HALLWAY, box(0, 20, 30, 30)),
    ])
    result, checks = score_exposure(plan, spec)
    rows = {r["room_id"]: r for r in checks["rear_exposure"]["rooms"]}
    assert not rows["kitchen"]["passed"]
    assert rows["hall"]["passed"]
    assert checks["rear_exposure"]["passed"]
    assert result.result.passed_critical
    _, strict = score_exposure(plan, spec, ExteriorExposureComplianceSettings(rear_minimum_length=35))
    assert not strict["rear_exposure"]["passed"]


def test_exposure_requires_one_continuous_segment_not_sum():
    plan, spec = make_plan([
        ("bedroom", RoomType.BEDROOM, box(0, 0, 15, 15)),
        ("kitchen", RoomType.KITCHEN, box(15, 0, 45, 30)),
    ])
    result, checks = score_exposure(plan, spec)
    row, = checks["bedroom_exposure"]["rooms"]
    assert sum(segment["length"] for segment in row["segments"]) > 20
    assert row["actual"] == 15
    assert not result.result.passed_critical
    result, _ = score_exposure(plan, spec, ExteriorExposureComplianceSettings(bedroom_minimum_length=15))
    assert result.result.passed_critical


@pytest.mark.parametrize(("rooms", "score"), [
    ([("living", RoomType.LIVING_ROOM, box(0, 20, 40, 100)),
      ("kitchen", RoomType.KITCHEN, box(0, 0, 40, 20))], 40),
    ([("dining", RoomType.DINING_ROOM, box(0, 0, 10, 10))], 50),
    ([("living", RoomType.LIVING_ROOM, box(0, 0, 20, 10)),
      ("bath", RoomType.BATHROOM, box(0, 10, 20, 30))], 50),
])
def test_room_placement_uses_actual_footprint_and_normalizes_applicable_weights(rooms, score):
    plan, spec = make_plan(rooms)
    _, _, row = evaluate(plan, spec, ROOM_PLACEMENT_QUALITY_KEY, RoomPlacementQualitySettings())
    assert row.raw_score == pytest.approx(score)


@pytest.mark.parametrize(("hall_width", "score"), [(10, 100), (15, 50), (20, 0)])
def test_hallway_to_living_ratio(hall_width, score):
    plan, spec = make_plan([
        ("living", RoomType.LIVING_ROOM, box(0, 0, 20, 20)),
        ("hall", RoomType.HALLWAY, box(20, 0, 20 + hall_width, 20)),
    ])
    _, _, row = evaluate(plan, spec, LIVING_SPACE_QUALITY_KEY,
                         LivingSpaceQualitySettings(living_balance_weight=0, hallway_balance_weight=1))
    assert row.raw_score == pytest.approx(score)


@pytest.mark.parametrize("privacy_first", [True, False])
def test_hallway_utilization_uses_selected_private_paths_independently_of_evaluator_order(privacy_first):
    plan, spec = make_plan([
        ("a", RoomType.BEDROOM, box(0, 0, 20, 20)),
        ("living", RoomType.LIVING_ROOM, box(20, 0, 40, 20)),
        ("b", RoomType.BEDROOM, box(40, 0, 60, 20)),
        ("hall", RoomType.HALLWAY, box(0, 20, 60, 35)),
        ("unused", RoomType.HALLWAY, box(60, 20, 80, 35)),
    ])
    connect(plan, "a", "living", (20, 5), (20, 15))
    connect(plan, "living", "b", (40, 5), (40, 15))
    connect(plan, "a", "hall", (5, 20), (15, 20))
    connect(plan, "b", "hall", (45, 20), (55, 20))
    settings = ArchitecturalTrafficSettings(
        FloorTrafficQualitySettings(route_rules=(FloorTrafficRule(
            rule_id="bedroom_bedroom", source_type=RoomType.BEDROOM, target_type=RoomType.BEDROOM,
            preferred_maximum_distance=100, zero_score_distance=200,
        ),)), complete_bedroom_routes=True, route_weight=0, interference_weight=0,
        hallway_utilization_weight=100,
    )
    config = create_default_config()
    config = replace(config, critical_gates_only=True, evaluators=(
        *(rule for rule in config.evaluators
          if rule.key in (GEOMETRY_INTEGRITY_KEY, ENCLOSED_VOIDS_KEY)),
        EvaluatorRule(ARCHITECTURAL_TRAFFIC_KEY, FUNCTIONAL_GROUP, settings,
                      order=20 if privacy_first else 10),
        EvaluatorRule(PRIVATE_ZONE_QUALITY_KEY, FUNCTIONAL_GROUP, PrivateZoneQualitySettings(),
                      order=10 if privacy_first else 20),
    ))
    execution = score_floor_plan(
        FloorPlanScoringRequest(plan, spec), config=config, include_details=True
    )
    assert execution.details is not None
    row = next(r for r in execution.details.evaluator_results if r.evaluator_key == ARCHITECTURAL_TRAFFIC_KEY)
    assert row.raw_score == pytest.approx(75)
    assert isinstance(row.visualization_payload, dict)
    halls = {r["room_id"]: r for r in row.visualization_payload["hallway_utilization"]["rooms"]}
    assert halls["hall"]["traffic_trip_count"] == 0
    assert halls["hall"]["privacy_trip_count"] == 1
    assert not halls["unused"]["used"]
