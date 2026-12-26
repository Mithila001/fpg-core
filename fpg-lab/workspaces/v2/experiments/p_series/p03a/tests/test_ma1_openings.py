"""Exercise the actual Core opening solver using P03A's stored policy."""
from copy import deepcopy
from dataclasses import replace
from math import hypot

import pytest
from experiments.p_series.p03a.configuration import default_profile
from experiments.p_series.p03a.opening_view import reachable_rooms
from experiments.p_series.p03a.openings import decode_opening_config
from experiments.p_series.plan_view import result_payload
from fpg_core.domain import (
    FloorPlan,
    FloorPlanRoom,
    OpeningPurpose,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomType,
)
from fpg_core.floor_plan_openings import (
    OpeningGenerationRequest,
    OpeningGenerationStatus,
    generate_openings,
)
from fpg_core.floor_plan_openings.features.interior_doors import InteriorDoorFeature
from fpg_core.geometry_analysis import WallAnalysisConfig, analyze_wall_topology
from infrastructure.visualization.openings import opening_category

from fpg_lab.foundation.serialization import to_jsonable


def rectangle(x1, y1, x2, y2):
    return Polygon(tuple(Point(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))))


def test_garage_connection_is_optional():
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 40, 40)),
        FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rectangle(0, 0, 20, 10)),
        FloorPlanRoom(RoomId("garage"), RoomType.GARAGE, "Garage", rectangle(20, 0, 28, 10)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.solved
    assert result.floor_plan is not None
    assert not any("garage" in opening.connected_room_ids for opening in result.floor_plan.openings)
    required = replace(config, policy=replace(config.policy, required_access_room_types=(
        *config.policy.required_access_room_types, RoomType.GARAGE)))
    assert not generate_openings(OpeningGenerationRequest(source), config=required).result.solved


def test_local_opening_policy():
    payload = default_profile()["ma2"]["opening_generation"]
    config = decode_opening_config(payload)
    assert config.interior_doors.resolve((RoomType.BATHROOM, RoomType.HALLWAY)).preferred_clearance == 1
    for policy in (config.interior_doors.default, *(value for _, value in config.interior_doors.overrides),
                   config.secondary_entrance_policy):
        assert policy is not None
        assert (policy.door_width, policy.minimum_clearance, policy.minimum_shared_wall) == (8, 1, 10)
    assert config.main_entrance_policy is not None and config.main_entrance_policy.door_width == 12
    assert config.main_entrance_policy.minimum_shared_wall == 14
    assert config.cased_opening_width_range == (9, 25)
    assert config.cased_opening_policy is not None
    assert config.cased_opening_policy.minimum_clearance == 0
    assert config.cased_opening_policy.minimum_shared_wall == 9
    assert config.cased_opening_policy.center_remaining_space_threshold == 10
    assert config.cased_opening_policy.desired_minimum_clearance == 1
    assert config.interior_doors.default.center_remaining_space_threshold == 6
    assert config.interior_doors.resolve((RoomType.BATHROOM, RoomType.HALLWAY)).center_remaining_space_threshold == 3
    assert config.secondary_entrance_prefer_rear_end
    assert config.policy.require_living_hallway_connectivity
    assert config.policy.prefer_living_dining_cased_opening
    assert config.policy.prefer_living_hallway_cased_opening_per_wall
    assert config.policy.group_windows_by_wall
    assert config.policy.hallway_minimum_window_exposure == 50
    assert not config.policy.secondary_entrance_required
    assert decode_opening_config(to_jsonable(config)) == config


@pytest.mark.parametrize("hall_end", [79, 80])
def test_openings_after_geometry(hall_end):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 100), [
        FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rectangle(0, 0, 40, 10)),
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 40, 30)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hallway", rectangle(0, 30, 12, hall_end)),
        FloorPlanRoom(RoomId("bath"), RoomType.BATHROOM, "Bathroom", rectangle(0, hall_end, 10, hall_end + 10)),
        FloorPlanRoom(RoomId("bed"), RoomType.BEDROOM, "Bedroom", rectangle(12, 30, 40, 65)),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(12, 65, 40, hall_end + 10)),
    ])
    original = deepcopy(source)
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.solved, execution.details
    generated = execution.result.floor_plan
    assert generated is not None
    assert source == original
    assert generated.rooms == source.rooms
    assert generated.boundary == source.boundary

    main = next(o for o in generated.openings if o.purpose is OpeningPurpose.MAIN_ENTRANCE)
    assert hypot(main.end.x - main.start.x, main.end.y - main.start.y) == 12
    assert set(main.connected_room_ids) == {"living", "veranda"}
    passage = next(
        o for o in generated.openings
        if o.purpose is OpeningPurpose.CASED_OPENING
        and set(o.connected_room_ids) == {"living", "hall"}
    )
    assert set(passage.connected_room_ids) == {"living", "hall"}
    assert 9 <= hypot(passage.end.x - passage.start.x, passage.end.y - passage.start.y) <= 12
    assert min(passage.start.x, passage.end.x) >= 1
    assert max(passage.start.x, passage.end.x) <= 11
    bathroom = next(o for o in generated.openings if o.opening_type is OpeningType.DOOR and "bath" in o.connected_room_ids)
    assert bathroom.start == Point(1, hall_end) and bathroom.end == Point(9, hall_end)
    windows = [o for o in generated.openings if o.opening_type is OpeningType.WINDOW]
    living_windows = [o for o in windows if o.connected_room_ids == ("living",)]
    if len(living_windows) == 2:
        ordered = sorted(living_windows, key=lambda o: min(o.start.x, o.end.x))
        assert 0 <= min(ordered[1].start.x, ordered[1].end.x) - max(ordered[0].start.x, ordered[0].end.x) <= 1
    hall_windows = [o for o in windows if o.connected_room_ids == ("hall",)]
    assert not any("veranda" in o.connected_room_ids for o in windows)
    if hall_end == 79:
        assert not hall_windows
    if execution.result.status is OpeningGenerationStatus.OPTIMAL:
        assert len(living_windows) == 2
        assert all(o.start.y == o.end.y == 10 for o in living_windows)
        if hall_end == 80:
            assert len(hall_windows) == 2
    document = to_jsonable(generated)
    assert reachable_rooms(document) == {str(r.id) for r in generated.rooms}
    rooms = {r["id"]: r for r in document["rooms"]}
    assert opening_category(to_jsonable(passage), rooms) == "cased"
    data = result_payload(document, {"project_units_per_meter": 10}, "case", {}, "")
    assert any(o["category"] == "cased" for o in data["openings"])


@pytest.mark.parametrize("room_type,contact,expected", [
    (RoomType.BEDROOM, 9, False),
    (RoomType.BEDROOM, 10, True),
    (RoomType.HALLWAY, 8, False),
    (RoomType.HALLWAY, 9, True),
    (RoomType.VERANDA, 13, False),
    (RoomType.VERANDA, 14, True),
])
def test_minimum_opening_contacts(room_type, contact, expected):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 10, 40, 40)),
        FloorPlanRoom(RoomId("other"), room_type, "Other", rectangle(0, 0, contact, 10)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True).result
    assert result.solved is expected
    if expected:
        assert result.floor_plan is not None
        connection = next(o for o in result.floor_plan.openings
                          if set(o.connected_room_ids) == {"living", "other"} and o.opening_type is OpeningType.DOOR)
        expected_width = {RoomType.BEDROOM: 8, RoomType.HALLWAY: 9, RoomType.VERANDA: 12}[room_type]
        assert hypot(connection.end.x - connection.start.x, connection.end.y - connection.start.y) == expected_width



@pytest.mark.parametrize("span,threshold,centered", [
    (16, 6, True), (20, 10, True), (21, 10, False),
    (16, 5, False), (16, None, False),
])
def test_cased_passage_centering_uses_remaining_space(span, threshold, centered):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    assert config.cased_opening_policy is not None
    # Fix width and remove the soft clearance cost to isolate positioning.
    config = replace(
        config, enabled_features=("interior_doors", "exterior_doors"),
        cased_opening_width_range=(10, 10),
        cased_opening_policy=replace(
            config.cased_opening_policy, door_width=10, preferred_clearance=0,
            desired_minimum_clearance=None, center_remaining_space_threshold=threshold,
        ),
    )
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 40, 20)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 20, span, 40)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.status is OpeningGenerationStatus.OPTIMAL, result
    assert result.floor_plan is not None
    opening = next(o for o in result.floor_plan.openings if o.purpose is OpeningPurpose.CASED_OPENING)
    left, right = sorted((opening.start.x, opening.end.x))
    if centered:
        assert left == pytest.approx((span - 10) / 2)
        assert right == pytest.approx((span + 10) / 2)
    else:
        assert min(left, span - right) == pytest.approx(0)


@pytest.mark.parametrize("room_types,span,centered", [
    ((RoomType.BEDROOM, RoomType.LIVING_ROOM), 14, True),
    ((RoomType.BEDROOM, RoomType.LIVING_ROOM), 15, False),
    ((RoomType.BATHROOM, RoomType.LIVING_ROOM), 11, True),
    ((RoomType.BATHROOM, RoomType.LIVING_ROOM), 12, False),
])
def test_room_door_centering_threshold(room_types, span, centered):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("first"), room_types[0], "First", rectangle(0, 0, span, 10)),
        FloorPlanRoom(RoomId("second"), room_types[1], "Second", rectangle(0, 10, 40, 40)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.solved
    assert result.floor_plan is not None
    opening = next(
        o for o in result.floor_plan.openings
        if o.opening_type is OpeningType.DOOR and o.purpose is OpeningPurpose.ROOM_CONNECTION
    )
    left, right = sorted((opening.start.x, opening.end.x))
    if centered:
        assert left == pytest.approx((span - 8) / 2)
        assert right == pytest.approx((span + 8) / 2)
    else:
        assert (left + right) / 2 != pytest.approx(span / 2)


@pytest.mark.parametrize("span,width", [(9, 9), (10, 9), (11, 9), (14, 12), (17, 15)])
def test_cased_opening_clearance_candidates(span, width):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(
        config,
        cased_opening_policy=replace(
            config.cased_opening_policy, center_remaining_space_threshold=None
        ),
    )
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 40, 20)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 20, span, 40)),
    ])
    prepared = analyze_wall_topology(
        source,
        WallAnalysisConfig(config.geometry.coordinate_scale, config.geometry.tolerance),
    )
    demand = next(
        item for item in InteriorDoorFeature().build_demands(prepared, config)
        if item.purpose is OpeningPurpose.CASED_OPENING
    )
    assert sorted(option.width / prepared.scale for option in demand.options) == sorted(
        {min(15, span), 9, min(25, span), width}
    )


@pytest.mark.parametrize("side", ["west", "east"])
@pytest.mark.parametrize("prefer_rear", [False, True])
def test_secondary_entrance_prefers_rear_end(side, prefer_rear):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(
        config, enabled_features=("interior_doors", "exterior_doors"),
        secondary_entrance_prefer_rear_end=prefer_rear,
    )
    # Surround the kitchen on three sides so its only exterior wall is vertical.
    if side == "west":
        kitchen = rectangle(0, 10, 10, 30)
        points = ((0, 0), (40, 0), (40, 40), (0, 40), (0, 30), (10, 30), (10, 10), (0, 10))
        wall_x = 0
    else:
        kitchen = rectangle(30, 10, 40, 30)
        points = ((0, 0), (40, 0), (40, 10), (30, 10), (30, 30), (40, 30), (40, 40), (0, 40))
        wall_x = 40
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living",
                      Polygon(tuple(Point(x, y) for x, y in points))),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", kitchen),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.status is OpeningGenerationStatus.OPTIMAL, result
    assert result.floor_plan is not None
    door = next(o for o in result.floor_plan.openings if o.purpose is OpeningPurpose.SECONDARY_ENTRANCE)
    assert door.start.x == door.end.x == wall_x
    low, high = sorted((door.start.y, door.end.y))
    # Existing preferred clearance of 4 units still applies as a soft cost.
    assert (low, high) == pytest.approx((18, 26) if prefer_rear else (14, 22))



@pytest.mark.parametrize("room_types,expected", [
    ((RoomType.LIVING_ROOM, RoomType.HALLWAY), True),
    ((RoomType.LIVING_ROOM, RoomType.HALLWAY, RoomType.HALLWAY), True),
    ((RoomType.LIVING_ROOM, RoomType.HALLWAY, RoomType.HALLWAY, RoomType.HALLWAY), False),
    ((RoomType.LIVING_ROOM, RoomType.DINING_ROOM, RoomType.HALLWAY), False),
    ((RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.HALLWAY), False),
])
def test_living_hallway_connectivity(room_types, expected):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(
        config,
        enabled_features=("interior_doors", "exterior_doors"),
        # Isolate hallway connectivity from the independent kitchen door cap.
        policy=replace(config.policy, normal_connection_caps=tuple(
            (kind, 2 if kind is RoomType.KITCHEN else cap)
            for kind, cap in config.policy.normal_connection_caps
        )),
    )
    # A chain of rooms with no nonconsecutive contact isolates the route rule.
    source = FloorPlan(rectangle(0, 0, 20, 20 * len(room_types)), [
        FloorPlanRoom(RoomId(str(i)), kind, f"{kind.value} {i}", rectangle(0, 20 * i, 20, 20 * (i + 1)))
        for i, kind in enumerate(room_types)
    ])
    legacy = replace(config, policy=replace(config.policy, require_living_hallway_connectivity=False))
    old = generate_openings(OpeningGenerationRequest(source), config=legacy).result
    assert old.solved, old
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.solved is expected, execution.details
    if not expected:
        assert execution.result.status is OpeningGenerationStatus.INFEASIBLE
        assert execution.details is not None
        assert any(issue.code == "hallway_living_route_unavailable" for issue in execution.details.issues)
        # General accessibility alone is insufficient for extraction validation.
        from fpg_core.floor_plan_openings.exceptions import OpeningExtractionError
        from fpg_core.floor_plan_openings.validation import validate_generated_floor_plan
        from fpg_core.geometry_analysis import WallAnalysisConfig, analyze_wall_topology

        assert old.floor_plan is not None
        with pytest.raises(OpeningExtractionError, match="Hallways lack"):
            validate_generated_floor_plan(source, old.floor_plan, analyze_wall_topology(source, WallAnalysisConfig(config.geometry.coordinate_scale, config.geometry.tolerance)), config)
    else:
        assert execution.result.floor_plan is not None
        edges = {frozenset(o.connected_room_ids) for o in execution.result.floor_plan.openings
                 if o.opening_type is OpeningType.DOOR}
        assert all(frozenset((str(i), str(i + 1))) in edges for i in range(len(room_types) - 1))


def test_direct_hallway_passage_when_other_room_route_exists():
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(config, enabled_features=("interior_doors", "exterior_doors"))
    # Both direct and indirect (via dining) routes are geometrically possible.
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 40, 20)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 20, 20, 40)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hallway", rectangle(20, 20, 40, 40)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.solved and result.floor_plan is not None, result
    edges = {frozenset(o.connected_room_ids) for o in result.floor_plan.openings
             if o.opening_type is OpeningType.DOOR}
    assert frozenset(("living", "hall")) in edges
    # Dining still needs access: the rule does not prohibit other room connections.
    assert any("dining" in edge for edge in edges)



@pytest.mark.parametrize("living_cap,expected_passage", [(12, True), (2, False)])
def test_prefer_direct_living_dining_cased_opening(living_cap, expected_passage):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(
        config,
        enabled_features=("interior_doors", "exterior_doors"),
        policy=replace(config.policy, room_door_caps=tuple(
            (kind, living_cap if kind is RoomType.LIVING_ROOM else cap)
            for kind, cap in config.policy.room_door_caps
        )),
    )
    # A legal indirect route exists via hallway and kitchen. With a living
    # cap of two, its main entrance and required hall connection use both slots.
    source = FloorPlan(rectangle(0, 0, 40, 40), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(20, 0, 40, 20)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 0, 20, 20)),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(0, 20, 20, 40)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hallway", rectangle(20, 20, 40, 40)),
    ])
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.status is OpeningGenerationStatus.OPTIMAL, execution.details
    assert execution.result.floor_plan is not None
    assert execution.result.floor_plan is not None
    assert execution.details is not None
    assert "living_dining_cased_opening" in execution.details.objective_terms
    openings = execution.result.floor_plan.openings
    direct = [o for o in openings if o.purpose is OpeningPurpose.CASED_OPENING
              and set(o.connected_room_ids) == {"living", "dining"}]
    assert len(direct) == int(expected_passage)
    assert reachable_rooms(to_jsonable(execution.result.floor_plan)) == {"living", "dining", "kitchen", "hall"}


def test_no_living_dining_shared_wall_remains_feasible():
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(config, enabled_features=("interior_doors", "exterior_doors"))
    source = FloorPlan(rectangle(0, 0, 20, 60), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 20, 20)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rectangle(0, 20, 20, 40)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 40, 20, 60)),
    ])
    result = generate_openings(OpeningGenerationRequest(source), config=config).result
    assert result.solved, result
    assert result.floor_plan is not None
    assert not any(set(o.connected_room_ids) == {"living", "dining"} for o in result.floor_plan.openings)



@pytest.mark.parametrize("length,prefer_per_wall,living_cap,expected", [
    (30, True, 12, 2),   # two eligible perpendicular walls
    (30, False, 12, 1),  # original pair-based duplicate prevention
    (8, True, 12, 1),    # side wall shorter than the 9-unit hard minimum
    (30, True, 2, 1),    # one main entrance and one passage use the living-room cap
])
def test_living_hallway_cased_opening_per_wall(length, prefer_per_wall, living_cap, expected):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(
        config,
        enabled_features=("interior_doors", "exterior_doors"),
        policy=replace(
            config.policy,
            prefer_living_hallway_cased_opening_per_wall=prefer_per_wall,
            room_door_caps=tuple(
                (kind, living_cap if kind is RoomType.LIVING_ROOM else cap)
                for kind, cap in config.policy.room_door_caps
            ),
        ),
    )
    # One L-shaped hallway shares the top and right walls of the living room.
    source = FloorPlan(rectangle(0, 0, 40, length + 10), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 30, length)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", Polygon(tuple(
            Point(x, y) for x, y in ((0, length), (30, length), (30, 0),
                                    (40, 0), (40, length + 10), (0, length + 10))
        ))),
    ])
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.status is OpeningGenerationStatus.OPTIMAL, execution.details
    assert execution.result.floor_plan is not None
    assert execution.result.floor_plan is not None
    passages = [o for o in execution.result.floor_plan.openings
                if o.purpose is OpeningPurpose.CASED_OPENING
                and set(o.connected_room_ids) == {"living", "hall"}]
    assert len(passages) == expected
    assert all(9 <= hypot(o.end.x - o.start.x, o.end.y - o.start.y) <= 25 for o in passages)
    if expected == 2:
        assert sum(o.start.y == o.end.y == length for o in passages) == 1
        assert sum(o.start.x == o.end.x == 30 for o in passages) == 1
    assert reachable_rooms(to_jsonable(execution.result.floor_plan)) == {"living", "hall"}


@pytest.mark.parametrize("room_type", [RoomType.BEDROOM, RoomType.KITCHEN, RoomType.BATHROOM])
@pytest.mark.parametrize("hall_height", [8, 20])
def test_hallway_access_preference_and_living_fallback(room_type, hall_height):
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(config, enabled_features=("interior_doors", "exterior_doors"))
    source = FloorPlan(rectangle(0, 0, 40, 20 + hall_height), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 20, 20)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rectangle(0, 20, 20, 20 + hall_height)),
        FloorPlanRoom(RoomId("room"), room_type, "Room", rectangle(20, 0, 40, 20 + hall_height)),
    ])
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.status is OpeningGenerationStatus.OPTIMAL, execution.details
    connections = [opening for opening in execution.result.floor_plan.openings
                   if opening.opening_type is OpeningType.DOOR and len(opening.connected_room_ids) == 2
                   and "room" in opening.connected_room_ids]
    assert len(connections) == 1
    expected = "hall" if hall_height >= (9 if room_type is RoomType.KITCHEN else 10) else "living"
    assert expected in connections[0].connected_room_ids
    if room_type is RoomType.KITCHEN and expected == "hall":
        assert connections[0].purpose is OpeningPurpose.CASED_OPENING


def test_dining_hallway_multiple_walls_and_living_passage():
    config = decode_opening_config(default_profile()["ma2"]["opening_generation"])
    config = replace(config, enabled_features=("interior_doors", "exterior_doors"))
    source = FloorPlan(rectangle(0, 0, 40, 50), [
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 30, 10)),
        FloorPlanRoom(RoomId("dining"), RoomType.DINING_ROOM, "Dining", rectangle(0, 10, 30, 40)),
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", Polygon(tuple(
            Point(x, y) for x, y in ((30, 0), (40, 0), (40, 50), (0, 50), (0, 40), (30, 40))
        ))),
    ])
    execution = generate_openings(OpeningGenerationRequest(source), config=config, include_details=True)
    assert execution.result.status is OpeningGenerationStatus.OPTIMAL, execution.details
    passages = [o for o in execution.result.floor_plan.openings
                if o.purpose is OpeningPurpose.CASED_OPENING and "dining" in o.connected_room_ids]
    assert sum("hall" in o.connected_room_ids for o in passages) == 2
    assert sum("living" in o.connected_room_ids for o in passages) == 1
