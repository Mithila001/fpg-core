"""Optional hallway presence is structural, not a relaxable geometry constraint."""
from dataclasses import replace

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
    SoftConstraintUse,
    SolverConfig,
    generate_floor_plan,
)


def test_hallway_count_range_can_exclude_or_include_candidates():
    rooms = tuple(
        RoomSpec(id=RoomId(name), name=name, room_type=kind, size=RoomSizeSpec(10, 10, 100, 100))
        for name, kind in (("living", RoomType.LIVING_ROOM), ("hall_1", RoomType.HALLWAY),
                           ("hall_2", RoomType.HALLWAY))
    )
    spec = FloorPlanGenerationSpec(floor=FloorSpec(20, 10), rooms=rooms, room_relations=())
    profile = FloorPlanSolverConfig(
        name="optional", hard_constraints=(),
        soft_constraints=(SoftConstraintUse("hallway_efficiency", 1),
                          SoftConstraintUse("fully_shared_wall", 1, {
                              "rules": ({"room_types": (RoomType.HALLWAY,), "minimum_shared_sides": 1,
                                         "arrangement": "adjacent", "uncovered_length_tolerance": 0},)
                          })),
        solver=SolverConfig(max_time_seconds=5, num_search_workers=1),
        hallway_count_range=(1, 2),
    )
    result = generate_floor_plan(FloorPlanSolveRequest(spec), config=profile).result
    assert result.solved
    assert len(result.floor_plan.rooms) == 2
    required = generate_floor_plan(
        FloorPlanSolveRequest(spec), config=replace(profile, hallway_count_range=None)
    ).result
    assert not required.solved
    larger = replace(spec, floor=FloorSpec(30, 10))
    full = profile.with_hard_constraints(HardConstraintUse("minimum_coverage", {"ratio": 1}))
    result = generate_floor_plan(FloorPlanSolveRequest(larger), config=full).result
    assert result.solved
    assert len(result.floor_plan.rooms) == 3
