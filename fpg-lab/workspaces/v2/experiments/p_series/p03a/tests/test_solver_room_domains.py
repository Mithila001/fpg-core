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
    assert [values[x.Index()] for x in (v.x, v.y, v.width, v.length)] == [8, 16, 8, 4]
    assert cp_model.CpSolver().Solve(context.model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    tie_seed = replace(seed, rooms={"r": replace(seed.rooms["r"], x=6, width=6)})
    context = create_model_context(problem(item, tie_seed), config)
    apply_seed_policy(context)
    hint = context.model.Proto().solution_hint
    values = dict(zip(list(hint.vars), list(hint.values)))
    v = context.room_variables["r"]
    assert values[v.x.Index()] == values[v.width.Index()] == 4


def test_area_tightens_dimensions_on_grid():
    for axis in (RoomWidthAxis.X, RoomWidthAxis.Y, RoomWidthAxis.ANY):
        for swap in (False, True):
            limits = dict(min_width=2, max_width=20, min_length=8, max_length=10)
            if swap:
                limits = dict(min_width=8, max_width=10, min_length=2, max_length=20)
            item = room(**limits, width_axis=axis, max_short_side=20, min_area=60, max_area=100)
            model = cp_model.CpModel()
            variables = _create_room_variables(model, problem(item), item, coordinate_step=2)
            assert domain(variables.width) == ([8, 10] if swap else [6, 12])
            assert domain(variables.length) == ([6, 12] if swap else [8, 10])
            solver = cp_model.CpSolver()
            assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    item = room(min_width=2, max_width=20, min_length=8, max_length=10,
                max_short_side=20, min_area=60, max_area=100)
    seed = PreparedSeed(SeedSource.EXISTING_FLOOR_PLAN,
                        {"r": PreparedRoomSeed("r", "r", 0, 0, 18, 8)})
    config = FloorPlanSolverConfig("test", (), (), preparation=PreparationConfig(coordinate_step=2))
    context = create_model_context(problem(item, seed), config)
    apply_seed_policy(context)
    hint = context.model.Proto().solution_hint
    values = dict(zip(list(hint.vars), list(hint.values)))
    assert values[context.room_variables["r"].width.Index()] == 12


def test_area_empty_range_and_flexible_orientations():
    item = room(min_width=4, min_length=4, max_width=8, max_length=8,
                max_short_side=8, min_area=65, max_area=80)
    for optional in (False, True):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, problem(item), item, optional, 4)
        solver = cp_model.CpSolver()
        status = solver.Solve(model)
        if optional:
            assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            assert solver.Value(variables.present) == 0
        else:
            assert status == cp_model.INFEASIBLE

    item = room(width_axis=RoomWidthAxis.ANY, max_short_side=4, min_area=48, max_area=48)
    for width, length in ((4, 12), (12, 4)):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, problem(item), item, coordinate_step=4)
        model.Add(variables.width == width)
        model.Add(variables.length == length)
        assert cp_model.CpSolver().Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def test_position_and_endpoint_domains_use_area_minima():
    item = room(min_width=2, max_width=20, min_length=8, max_length=10,
                max_short_side=20, min_area=60, max_area=100)
    prepared = replace(problem(item), floor=PreparedFloor(21, 23))
    for optional in (False, True):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, prepared, item, optional, 2)
        assert domain(variables.x) == domain(variables.y) == [0, 14]
        assert domain(variables.x_end) == ([0, 0, 6, 21] if optional else [6, 21])
        assert domain(variables.y_end) == ([0, 0, 8, 23] if optional else [8, 23])
        for name in ("x", "y"):
            index = next(i for i, v in enumerate(model.Proto().variables) if v.name == f"r_{name}_grid")
            assert domain(model.GetIntVarFromProtoIndex(index)) == [0, 7]
        model.Add(variables.x == 14)
        model.Add(variables.present == 1)
        assert cp_model.CpSolver().Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        model = cp_model.CpModel()
        variables = _create_room_variables(model, prepared, item, optional, 2)
        model.Add(variables.y == 14)
        model.Add(variables.present == 1)
        assert cp_model.CpSolver().Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    small = replace(prepared, floor=PreparedFloor(5, 23))
    for optional in (False, True):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, small, item, optional, 2)
        solver = cp_model.CpSolver()
        status = solver.Solve(model)
        if optional:
            assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            assert all(solver.Value(v) == 0 for v in (variables.present, variables.x, variables.y,
                       variables.width, variables.length, variables.area, variables.x_end, variables.y_end))
        else:
            assert status == cp_model.INFEASIBLE
