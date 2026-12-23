from dataclasses import replace

from ortools.sat.python import cp_model

from fpg_core.domain import RoomType, RoomWidthAxis
from fpg_core.floor_plan_solver.config import FloorPlanSolverConfig, PreparationConfig, SeedPolicy, SeedSource
from fpg_core.floor_plan_solver.model import _create_room_variables, apply_seed_policy, create_model_context
from fpg_core.floor_plan_solver.preparation import (
    CoordinateScale, PreparedFloor, PreparedProblem, PreparedRoom, PreparedRoomSeed, PreparedSeed,
)


def room(**changes):
    return replace(PreparedRoom("r", "r", "r", RoomType.HALLWAY, "r", 3, 17, 3, 17, 9,
                                RoomWidthAxis.X, 10, 200), **changes)


def problem(item, seed=None):
    return PreparedProblem(PreparedFloor(20, 20), (item,), (), CoordinateScale(1), seed)


def domain(variable):
    return variable.domain.flattened_intervals()


def test_domains_and_fixed_axis():
    for axis, width, length in ((RoomWidthAxis.X, [4, 8], [4, 16]),
                                (RoomWidthAxis.Y, [4, 16], [4, 8]),
                                (RoomWidthAxis.ANY, [4, 16], [4, 16])):
        model = cp_model.CpModel()
        item = room(width_axis=axis)
        variables = _create_room_variables(model, problem(item), item, coordinate_step=4)
        assert domain(variables.width) == width
        assert domain(variables.length) == length
        assert domain(variables.area) == [10, 200]
        grid_index = next(i for i, v in enumerate(model.Proto().variables) if v.name == "r_width_grid")
        assert domain(model.GetIntVarFromProtoIndex(grid_index)) == [width[0] // 4, width[1] // 4]
        assert cp_model.CpSolver().Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def test_optional_absence_and_empty_grid_ranges():
    item = room(min_width=5, max_width=7)
    for optional in (False, True):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, problem(item), item, optional, 4)
        solver = cp_model.CpSolver()
        status = solver.Solve(model)
        if optional:
            assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            assert [solver.Value(v) for v in (variables.present, variables.x, variables.y,
                    variables.width, variables.length, variables.area, variables.x_end, variables.y_end)] == [0] * 8
            model.Add(variables.present == 1)
            assert cp_model.CpSolver().Solve(model) == cp_model.INFEASIBLE
        else:
            assert status == cp_model.INFEASIBLE

    model = cp_model.CpModel()
    item = room()
    variables = _create_room_variables(model, problem(item), item, True, 4)
    assert domain(variables.width) == [0, 0, 4, 8]
    assert domain(variables.area) == [0, 0, 10, 200]
    model.Add(variables.present == 1)
    model.Add(variables.width == 0)
    assert cp_model.CpSolver().Solve(model) == cp_model.INFEASIBLE
    model = cp_model.CpModel()
    variables = _create_room_variables(model, problem(item), item, True, 4)
    model.Add(variables.present == 0)
    solver = cp_model.CpSolver()
    assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert all(solver.Value(v) == 0 for v in (variables.x, variables.y, variables.width,
                                               variables.length, variables.area, variables.x_end, variables.y_end))

    config = FloorPlanSolverConfig("test", (), (), preparation=PreparationConfig(coordinate_step=4),
                                   hallway_count_range=(1, 1))
    empty_room = room(min_width=5, max_width=7)
    context = create_model_context(problem(empty_room), config)
    assert cp_model.CpSolver().Solve(context.model) == cp_model.INFEASIBLE


def test_hints_use_receiving_grid_and_bounds():
    item = room()
    seed = PreparedSeed(SeedSource.EXISTING_FLOOR_PLAN,
                        {"r": PreparedRoomSeed("r", "r", 7, 19, 15, 2)})
    config = FloorPlanSolverConfig("test", (), (), preparation=PreparationConfig(coordinate_step=4), seed=SeedPolicy())
    context = create_model_context(problem(item, seed), config)
    apply_seed_policy(context)
    hint = context.model.Proto().solution_hint
    values = dict(zip(list(hint.vars), list(hint.values)))
    v = context.room_variables["r"]
    assert [values[x.Index()] for x in (v.x, v.y, v.width, v.length)] == [8, 20, 8, 4]
    assert cp_model.CpSolver().Solve(context.model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    tie_seed = replace(seed, rooms={"r": replace(seed.rooms["r"], x=6, width=6)})
    context = create_model_context(problem(item, tie_seed), config)
    apply_seed_policy(context)
    hint = context.model.Proto().solution_hint
    values = dict(zip(list(hint.vars), list(hint.values)))
    v = context.room_variables["r"]
    assert values[v.x.Index()] == values[v.width.Index()] == 4
