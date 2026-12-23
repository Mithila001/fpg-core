from dataclasses import replace

import pytest

from fpg_core.domain import FloorPlanGenerationSpec, FloorSpec, RoomId, RoomSizeSpec, RoomSpec, RoomType
from fpg_core.floor_plan_solver import (
    FloorPlanSolveRequest, FloorPlanSolverConfig, HardConstraintUse, PreparationConfig,
    RoomPlacementHint, SeedPolicy, SeedSource, SolverConfig, SolverStatus,
    analyze_infeasibility, generate_floor_plan,
)
from fpg_lab.experiments.m_series.ma2.constraints import build_registry


@pytest.mark.parametrize("key", ["room_relations", "hallway_connectivity"])
def test_ma1_custom_groups_are_assumption_enabled(key):
    kinds = (RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.HALLWAY)
    rooms = tuple(
        RoomSpec(RoomId(kind.value), kind, kind.value, RoomSizeSpec(10, 10, 100, 100))
        for kind in kinds
    )
    spec = FloorPlanGenerationSpec(FloorSpec(70, 20), rooms, ())
    hints = tuple(RoomPlacementHint(r.id, i * 20, 0, 10, 10) for i, r in enumerate(rooms))
    profile = FloorPlanSolverConfig(
        name="ma1-diagnostics-test",
        hard_constraints=(HardConstraintUse(key),), soft_constraints=(),
        solver=SolverConfig(max_time_seconds=5, num_search_workers=1),
        preparation=PreparationConfig(coordinate_scale=1),
        seed=SeedPolicy(source=SeedSource.CANDIDATE_HINTS, require_source=True,
                        apply_hints=False, position_tolerance=0, size_tolerance=0),
    )
    request = FloorPlanSolveRequest(spec, profile, hints)
    registry = build_registry()
    assert generate_floor_plan(request, registry=registry).result.status is SolverStatus.INFEASIBLE
    diagnostic = analyze_infeasibility(request, registry=registry)
    assert diagnostic.status is SolverStatus.INFEASIBLE
    assert diagnostic.conflicting_constraints == (key,)
    assert not diagnostic.always_enforced_constraints
    assert generate_floor_plan(
        replace(request, config=replace(profile, hard_constraints=())),
        registry=registry,
    ).result.solved
