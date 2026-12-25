from types import SimpleNamespace

from fpg_core.domain import (
    FloorPlan, FloorPlanGenerationSpec, FloorPlanRoom, FloorSpec, Point, Polygon,
    RoomId, RoomSizeSpec, RoomSpec, RoomType,
)
from fpg_core.floor_plan_post_processing.config import (
    ExteriorBoundaryRegularizationConfig, FloorPlanPostProcessingConfig,
    NumericPolicy, ProcessorUse,
)
from fpg_core.floor_plan_post_processing.contracts import PostProcessingRequest
from fpg_core.floor_plan_post_processing.processors.exterior_boundary_regularization import (
    ExteriorBoundaryRegularizationProcessor,
)
from fpg_core.floor_plan_post_processing.registry import ProcessorRegistry
from fpg_core.floor_plan_post_processing.api import post_process_floor_plan


def rect(x0, y0, x1, y1):
    return Polygon((Point(x0, y0), Point(x1, y0), Point(x1, y1), Point(x0, y1)))


def run(rooms, config=ExteriorBoundaryRegularizationConfig(), grid_size=1, minimum_width=2):
    boundary = rect(0, 0, 40, 40)
    plan = FloorPlan(boundary, rooms)
    specs = tuple(RoomSpec(r.id, r.room_type, r.name,
                           RoomSizeSpec(minimum_width, 40, 4, 1600)) for r in rooms)
    context = SimpleNamespace(numeric=NumericPolicy(1e-6, grid_size), include_details=True,
                              specification=FloorPlanGenerationSpec(FloorSpec(40, 40), specs, ()))
    execution = post_process_floor_plan(
        PostProcessingRequest(plan, context.specification),
        config=FloorPlanPostProcessingConfig(
            "regularization-test",
            (ProcessorUse("exterior_boundary_regularization", config,
                          required=True, validate_after=True),),
            numeric=context.numeric,
        ),
        registry=ProcessorRegistry((ExteriorBoundaryRegularizationProcessor(),)),
        include_details=True,
    )
    return execution.result.floor_plan, execution.details.executions[0].outcome


def test_general_rooms_align_with_expansion_and_shrinkage_within_allowances():
    rooms = [
        FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 10, 30)),
        FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(10, 7, 20, 30)),
    ]
    plan, outcome = run(rooms)
    assert outcome.metrics["accepted_corrections"] == 1
    assert {min(point.y for point in room.boundary.points) for room in plan.rooms} == {2}
    moves = [item.metrics for item in outcome.diagnostics if item.kind == "movement"]
    assert sorted((m["expansion"], m["shrinkage"]) for m in moves) == [(0, 2), (5, 0)]


def test_hallway_is_not_shrunk_and_offsets_over_detection_threshold_remain():
    rooms = [
        FloorPlanRoom(RoomId("hall"), RoomType.HALLWAY, "Hall", rect(0, 7, 10, 30)),
        FloorPlanRoom(RoomId("room"), RoomType.LIVING_ROOM, "Room", rect(10, 14, 20, 30)),
    ]
    plan, outcome = run(rooms)
    assert outcome.metrics["accepted_corrections"] == 0
    assert plan.rooms[0].boundary == rooms[0].boundary

    far_rooms = [
        FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 7, 10, 30)),
        FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(10, 16, 20, 30)),
    ]
    far_plan, far_outcome = run(far_rooms)
    assert far_outcome.metrics["accepted_corrections"] == 0
    assert [room.boundary for room in far_plan.rooms] == [room.boundary for room in far_rooms]


def test_veranda_can_expand_beyond_general_allowance_and_stays_in_original_extent():
    rooms = [
        FloorPlanRoom(RoomId("room"), RoomType.LIVING_ROOM, "Room", rect(0, 7, 10, 30)),
        FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda", rect(10, 20, 20, 30)),
        FloorPlanRoom(RoomId("extent"), RoomType.BEDROOM, "Extent", rect(30, 0, 40, 30)),
    ]
    config = ExteriorBoundaryRegularizationConfig(maximum_front_offset=20)
    plan, outcome = run(rooms, config)
    veranda = next(room for room in plan.rooms if room.room_type is RoomType.VERANDA)
    assert outcome.metrics["accepted_corrections"] == 1
    assert min(point.y for point in veranda.boundary.points) == 7
    assert min(point.y for point in veranda.boundary.points) >= 7
    move = next(item.metrics for item in outcome.diagnostics
                if item.kind == "movement" and item.room_id == veranda.id)
    assert move["expansion"] == 13


def test_back_left_and_right_profiles_use_their_directional_coordinates():
    cases = (
        ([FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 10, 20)),
          FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(10, 0, 20, 15))], "back", "max_y", 20),
        ([FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 20, 10)),
          FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(5, 10, 20, 20))], "left", "min_x", 0),
        ([FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 20, 10)),
          FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(0, 10, 15, 20))], "right", "max_x", 20),
    )
    for rooms, direction, measure, expected in cases:
        plan, outcome = run(rooms)
        assert outcome.metrics["accepted_corrections"] == 1, direction
        values = [getattr(point, measure.removeprefix("max_").removeprefix("min_"))
                  for room in plan.rooms for point in room.boundary.points]
        coordinate = max(values) if measure.startswith("max") else min(values)
        assert coordinate == expected, direction


def test_alignment_targets_follow_the_configured_grid():
    rooms = [
        FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 10, 30)),
        FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(10, 6, 20, 30)),
    ]
    plan, outcome = run(rooms, grid_size=2)
    assert outcome.metrics["accepted_corrections"] == 1
    assert {min(point.y for point in room.boundary.points) for room in plan.rooms} == {2}


def test_invalid_candidate_is_rejected_without_partial_room_changes():
    rooms = [
        FloorPlanRoom(RoomId("a"), RoomType.LIVING_ROOM, "A", rect(0, 0, 10, 5)),
        FloorPlanRoom(RoomId("b"), RoomType.KITCHEN, "B", rect(10, 7, 20, 30)),
    ]
    plan, outcome = run(rooms, minimum_width=4)
    assert outcome.metrics["accepted_corrections"] == 0
    assert outcome.metrics["rejected_corrections"] > 0
    assert [room.boundary for room in plan.rooms] == [room.boundary for room in rooms]
