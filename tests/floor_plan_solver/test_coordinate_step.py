from dataclasses import replace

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
    PreparationConfig,
    RoomPlacementHint,
    SeedPolicy,
    SeedSource,
    SolverConfig,
    generate_floor_plan,
)
from fpg_core.floor_plan_solver.exceptions import InvalidProfileError


def test_grid_and_seed_tolerance():
    room = RoomSpec(
        RoomId("room"), RoomType.BEDROOM, "Room", RoomSizeSpec(2, 10, 4, 100)
    )
    spec = FloorPlanGenerationSpec(FloorSpec(11, 11), (room,), ())
    config = FloorPlanSolverConfig(
        "grid",
        (),
        (),
        solver=SolverConfig(max_time_seconds=2, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1, coordinate_step=2),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, position_tolerance=0),
    )
    hint = RoomPlacementHint(room.id, 3, 3)
    assert not generate_floor_plan(
        FloorPlanSolveRequest(spec, (hint,)), config=config
    ).result.solved
    full = replace(config, preparation=PreparationConfig(coordinate_scale=1))
    assert generate_floor_plan(
        FloorPlanSolveRequest(spec, (hint,)), config=full
    ).result.solved
    config = replace(config, seed=replace(config.seed, position_tolerance=1))
    result = generate_floor_plan(
        FloorPlanSolveRequest(spec, (hint,)), config=config
    ).result
    assert result.solved
    points = result.floor_plan.rooms[0].boundary.points
    assert all(p.x % 2 == 0 and p.y % 2 == 0 for p in points)
    assert max(p.x for p in points) <= 11 and max(p.y for p in points) <= 11


def test_step_validation():
    for value in (0, -1, 1.5, True):
        with pytest.raises(InvalidProfileError):
            PreparationConfig(coordinate_step=value)
