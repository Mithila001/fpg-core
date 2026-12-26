"""The V2 Core registry permits one intermediary, but requires destinations."""
import pytest

from fpg_core.domain import (
    FloorPlanGenerationSpec,
    FloorSpec,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_solver import (
    FloorPlanSolverConfig,
    FloorPlanSolveRequest,
    HardConstraintUse,
    PreparationConfig,
    RoomPlacementHint,
    SeedPolicy,
    SeedSource,
    SolverConfig,
    generate_floor_plan,
)


@pytest.mark.parametrize("hall_count,destinations,count_range,expected", [
    (1, 1, None, True), (2, 2, None, True), (3, 3, None, False),
    (2, 1, None, False), (2, 1, (1, 1), True),
])
def test_hallway_path_and_destination(hall_count, destinations, count_range, expected):
    size = RoomSizeSpec(10, 10, 100, 100)
    rooms = [RoomSpec(RoomId("living"), RoomType.LIVING_ROOM, "Living", size)]
    hints = [RoomPlacementHint(rooms[0].id, 0, 0, 10, 10)]
    for index in range(hall_count):
        hall = RoomSpec(RoomId(f"hall{index}"), RoomType.HALLWAY, "Hall", size)
        rooms.append(hall)
        hints.append(RoomPlacementHint(hall.id, 10 * (index + 1), 0, 10, 10))
    for index in range(destinations):
        room = RoomSpec(RoomId(f"bed{index}"), RoomType.BEDROOM, "Bedroom", size)
        rooms.append(room)
        hints.append(RoomPlacementHint(room.id, 10 * (index + 1), 10, 10, 10))
    spec = FloorPlanGenerationSpec(FloorSpec(60, 40), tuple(rooms), ())
    profile = FloorPlanSolverConfig(
        name="hallway-path", hard_constraints=(HardConstraintUse("hallway_connectivity", {"minimum_overlap": 10}),),
        soft_constraints=(), solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
        hallway_count_range=count_range,
    )
    assert generate_floor_plan(FloorPlanSolveRequest(spec, tuple(hints)), config=profile).result.solved is expected
