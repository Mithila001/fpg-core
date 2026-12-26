from dataclasses import replace

import pytest
from ortools.sat.python import cp_model

from fpg_core.domain import (
    ConstraintStrength,
    FloorPlanGenerationSpec,
    FloorSpec,
    MatchPolicy,
    RoomId,
    RoomRelationSpec,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_solver import (
    INITIAL_GENERATION_PROFILE,
    FloorPlanSolver,
    FloorPlanSolverConfig,
    FloorPlanSolveRequest,
    HardConstraintUse,
    PreparationConfig,
    RoomPlacementHint,
    SeedPolicy,
    SeedSource,
    SolverConfig,
    SolverStatus,
    analyze_infeasibility,
    generate_floor_plan,
)
from fpg_core.floor_plan_solver.builder import build_model
from fpg_core.floor_plan_solver.preparation import prepare_problem


def config(*constraints):
    return FloorPlanSolverConfig(
        name="diagnostics-test",
        hard_constraints=tuple(constraints),
        soft_constraints=(),
        solver=SolverConfig(max_time_seconds=5, num_search_workers=1, random_seed=0),
        preparation=PreparationConfig(coordinate_scale=1),
    )


def room(key, kind):
    return RoomSpec(RoomId(key), kind, key, RoomSizeSpec(10, 10, 100, 100))


def simple_spec(width=40, length=20):
    living = room("living", RoomType.LIVING_ROOM)
    bedroom = room("bedroom", RoomType.BEDROOM)
    return FloorPlanGenerationSpec(
        FloorSpec(width, length),
        (living, bedroom),
        (RoomRelationSpec(living.id, (bedroom.id,), MatchPolicy.OR, ConstraintStrength.HARD),),
    )


def test_joint_conflict_and_normal_model_has_no_assumptions():
    spec = simple_spec()
    boundary = HardConstraintUse("boundary_placement", {"rules": [
        {"room_types": [RoomType.LIVING_ROOM], "side": "left"},
        {"room_types": [RoomType.BEDROOM], "side": "right"},
    ]})
    relation = HardConstraintUse("room_relations", {"minimum_overlap": 10})
    irrelevant = HardConstraintUse("minimum_coverage", {"ratio": 0})
    request = FloorPlanSolveRequest(spec)
    solver_config = config(boundary, relation, irrelevant)
    registry = FloorPlanSolver().registry
    built = build_model(prepare_problem(request, solver_config), solver_config, registry)
    assert not built.context.model.Proto().assumptions
    assert generate_floor_plan(request, config=solver_config).result.status is SolverStatus.INFEASIBLE

    result = analyze_infeasibility(request, config=solver_config)
    assert result.status is SolverStatus.INFEASIBLE
    assert {"boundary_placement", "room_relations"} <= set(result.conflicting_constraints)
    assert not result.always_enforced_constraints
    for use in (boundary, relation):
        assert generate_floor_plan(
            request, config=config(use)
        ).result.solved


def test_structural_infeasibility_is_not_blame_assigned():
    request = FloorPlanSolveRequest(simple_spec(10, 10))
    result = analyze_infeasibility(
        request, config=config(HardConstraintUse("minimum_coverage", {"ratio": 0}))
    )
    assert result.status is SolverStatus.INFEASIBLE
    assert result.conflicting_constraints == ()


def test_coverage_conflict():
    request = FloorPlanSolveRequest(simple_spec())
    result = analyze_infeasibility(
        request, config=config(HardConstraintUse("minimum_coverage", {"ratio": 0.9}))
    )
    assert result.status is SolverStatus.INFEASIBLE
    assert result.conflicting_constraints == ("minimum_coverage",)


def test_unknown_is_not_a_conflict_report(monkeypatch):
    class TimedOut:
        def __init__(self):
            from types import SimpleNamespace

            self.parameters = SimpleNamespace()

        def Solve(self, _model):
            return cp_model.UNKNOWN

        def WallTime(self):
            return 0.01

        def SufficientAssumptionsForInfeasibility(self):
            raise AssertionError("No proof was returned")

    monkeypatch.setattr(cp_model, "CpSolver", TimedOut)
    result = analyze_infeasibility(
        FloorPlanSolveRequest(simple_spec()), config=config()
    )
    assert result.status is SolverStatus.UNKNOWN
    assert not result.conflicting_constraints


def test_uninstrumented_custom_rule_is_reported_as_always_enforced():
    class Uninstrumented:
        key = "custom"

        def apply(self, context, _settings):
            context.model.AddBoolOr([])

    registry = FloorPlanSolver().registry.register_hard(Uninstrumented())
    request = FloorPlanSolveRequest(simple_spec())
    result = analyze_infeasibility(
        request, config=config(HardConstraintUse("custom")), registry=registry
    )
    assert result.status is SolverStatus.INFEASIBLE
    assert result.always_enforced_constraints == ("custom",)
    assert result.assumed_constraints == result.conflicting_constraints == ()


def fixed_request(*uses):
    kinds = list(RoomType) + [RoomType.HALLWAY]
    rooms = tuple(room(f"r{i}", kind) for i, kind in enumerate(kinds))
    living = next(r for r in rooms if r.room_type is RoomType.LIVING_ROOM)
    bedroom = next(r for r in rooms if r.room_type is RoomType.BEDROOM)
    spec = FloorPlanGenerationSpec(
        FloorSpec(80, 80), rooms,
        (RoomRelationSpec(living.id, (bedroom.id,), MatchPolicy.OR, ConstraintStrength.HARD),),
    )
    hints = tuple(
        RoomPlacementHint(r.id, (i % 4) * 15, (i // 4) * 15, 10, 10)
        for i, r in enumerate(rooms)
    )
    profile = replace(config(*uses), seed=SeedPolicy(
        source=SeedSource.CANDIDATE_HINTS, require_source=True,
        apply_hints=False, position_tolerance=0, size_tolerance=0,
    ))
    return FloorPlanSolveRequest(spec, hints), profile


@pytest.mark.parametrize("use", INITIAL_GENERATION_PROFILE.hard_constraints, ids=lambda use: use.key)
def test_default_hard_group_preserves_feasibility(use):
    request, solver_config = fixed_request(use)
    assert generate_floor_plan(
        request, config=replace(solver_config, hard_constraints=())
    ).result.solved
    ordinary = generate_floor_plan(request, config=solver_config).result
    diagnostic = analyze_infeasibility(request, config=solver_config)
    assert diagnostic.assumed_constraints == (use.key,)
    assert diagnostic.status in (SolverStatus.OPTIMAL, SolverStatus.INFEASIBLE)
    assert diagnostic.status.has_solution == ordinary.solved
    if ordinary.status is SolverStatus.INFEASIBLE:
        assert diagnostic.conflicting_constraints == (use.key,)


def test_returned_core_is_sufficient_with_shared_geometry_helpers():
    request, solver_config = fixed_request(*INITIAL_GENERATION_PROFILE.hard_constraints)
    diagnostic = analyze_infeasibility(request, config=solver_config)
    assert diagnostic.status is SolverStatus.INFEASIBLE
    assert diagnostic.conflicting_constraints
    selected = set(diagnostic.conflicting_constraints)
    subset = replace(solver_config, hard_constraints=tuple(
        use for use in solver_config.hard_constraints if use.key in selected
    ))
    assert generate_floor_plan(
        request, config=subset
    ).result.status is SolverStatus.INFEASIBLE
