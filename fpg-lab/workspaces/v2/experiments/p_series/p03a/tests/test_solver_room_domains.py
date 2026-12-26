from dataclasses import replace

from ortools.sat.python import cp_model

from fpg_core.domain import RoomType, RoomWidthAxis
from fpg_core.floor_plan_solver.config import FloorPlanSolverConfig, PreparationConfig, SeedPolicy, SeedSource
from fpg_core.floor_plan_solver.model import ModelContext, _create_room_variables, apply_seed_policy, create_model_context
from fpg_core.floor_plan_solver.constraints.geometry import adjacency_literal, exact_or_literal, frontmost_wall_y
from fpg_core.floor_plan_solver.preparation import (
    CoordinateScale, PreparedFloor, PreparedProblem, PreparedRelation, PreparedRoom, PreparedRoomSeed, PreparedSeed,
)
from fpg_core.floor_plan_solver.constraints.room_specific.h_hallway_parallel_overlap import HallwayParallelOverlapConstraint
from fpg_core.floor_plan_solver.constraints.room_specific.h_attached_bathroom_pairing import _exact_equality_literal
from fpg_core.floor_plan_solver.constraints.s_room_size_relations import RoomSizeRelationsConstraint
from fpg_core.floor_plan_solver.constraints.s_room_relations import SoftRoomRelationsConstraint
from fpg_core.floor_plan_solver.constraints.h_room_zoning import RoomZoningConstraint
from fpg_core.floor_plan_solver.constraints.exposure_rules import apply_rules, SoftExteriorWallExposure
from fpg_core.floor_plan_solver.constraints.h_fully_shared_wall import SoftFullySharedWallConstraint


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


def test_exact_or_literals():
    config = FloorPlanSolverConfig("test", (), ())
    model = cp_model.CpModel()
    context = ModelContext(model, problem(room()), config, {})
    a, b = model.NewBoolVar("a"), model.NewBoolVar("b")
    false = exact_or_literal(context, (), "empty")
    assert exact_or_literal(context, (a,), "single") is a
    assert exact_or_literal(context, (a.Not(),), "negative").Not().Index() == a.Index()
    either = exact_or_literal(context, (a, b), "or")
    model.Add(a == 0)
    model.Add(b == 1)
    model.AddImplication(false.Not(), either)
    model.Add(a == 0).OnlyEnforceIf(false.Not())
    solver = cp_model.CpSolver()
    assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(false) == 0 and solver.Value(false.Not()) == 1
    assert solver.Value(either) == 1
    model.Add(b == 0).OnlyEnforceIf(a)
    model.Add(either == 0)
    assert cp_model.CpSolver().Solve(model) == cp_model.INFEASIBLE


def test_frontmost_mandatory_and_optional():
    item = room()
    model = cp_model.CpModel()
    mandatory = _create_room_variables(model, problem(item), item, coordinate_step=1)
    other = replace(item, id="other", id_key="other", variable_name="other")
    optional = _create_room_variables(model, problem(other), other, optional=True)
    context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()),
                           {"r": mandatory, "other": optional})
    front = frontmost_wall_y(context)
    assert sum(v.name.startswith("front_candidate") for v in model.Proto().variables) == 1
    model.Add(mandatory.y == 6)
    model.Add(optional.present == 0)
    solver = cp_model.CpSolver()
    assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(front) == 6
    model = cp_model.CpModel()
    mandatory = _create_room_variables(model, problem(item), item)
    optional = _create_room_variables(model, problem(other), other, optional=True)
    context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()),
                           {"r": mandatory, "other": optional})
    front = frontmost_wall_y(context)
    model.Add(mandatory.y == 6)
    model.Add(optional.present == 1)
    model.Add(optional.y == 2)
    solver = cp_model.CpSolver()
    assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(front) == 2
    model = cp_model.CpModel()
    context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), {})
    frontmost_wall_y(context)
    baseline = cp_model.CpModel()
    baseline.AddMinEquality(baseline.NewIntVar(0, 20, "front"), [])
    assert bool(model.Validate()) == bool(baseline.Validate())


def test_adjacency_uses_effective_present_minima():
    first_room = room(min_width=2, min_length=8, max_length=10, max_short_side=20,
                      min_area=60, max_area=100)
    second_room = replace(first_room, id="other", id_key="other", variable_name="other",
                          min_area=16, min_length=2, max_length=17, max_area=200)
    for overlap, expected in ((6, 23), (2, 19), (9, 27)):
        model = cp_model.CpModel()
        first = _create_room_variables(model, problem(first_room), first_room, coordinate_step=2)
        second = _create_room_variables(model, problem(second_room), second_room, optional=True, coordinate_step=2)
        context = ModelContext(model, problem(first_room), FloorPlanSolverConfig("test", (), ()),
                               {"r": first, "other": second})
        assert (first.min_width, first.min_length) == (6, 8)
        before = len(model.Proto().constraints)
        adjacent = adjacency_literal(context, first, second, overlap)
        assert len(model.Proto().constraints) - before == expected
        assert adjacency_literal(context, second, first, overlap) is adjacent
        model.Add(adjacent == 1)
        model.Add(second.present == 0)
        assert cp_model.CpSolver().Solve(model) == cp_model.INFEASIBLE

    model = cp_model.CpModel()
    first = _create_room_variables(model, problem(first_room), first_room, coordinate_step=2)
    second = _create_room_variables(model, problem(second_room), second_room, optional=True, coordinate_step=2)
    context = ModelContext(model, problem(first_room), FloorPlanSolverConfig("test", (), ()),
                           {"r": first, "other": second})
    adjacent = adjacency_literal(context, first, second, 6)
    model.Add(adjacent == 1)
    model.Add(first.x == 0)
    model.Add(first.y == 0)
    model.Add(first.width == 6)
    model.Add(first.length == 10)
    model.Add(second.x == 6)
    model.Add(second.y == 0)
    model.Add(second.width == 4)
    model.Add(second.length == 10)
    solver = cp_model.CpSolver()
    assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(second.present) == 1


def test_parallel_overlap_orientations_and_diagnostics():
    model = cp_model.CpModel()
    item = room()
    variables = _create_room_variables(model, problem(item), item)
    context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), {"r": variables})
    before = len(model.Proto().variables)
    HallwayParallelOverlapConstraint().apply(context, {})
    assert len(model.Proto().variables) == before
    for first_size, second_size, absent, guard, feasible in (
        ((8, 8), (8, 8), False, True, False),
        ((6, 10), (6, 10), False, True, False),
        ((10, 6), (6, 10), False, True, True),
        ((8, 8), (8, 8), True, True, True),
        ((8, 8), (8, 8), False, False, True),
    ):
        item = room(width_axis=RoomWidthAxis.ANY, max_short_side=17)
        other = replace(item, id="s", id_key="s", variable_name="s")
        model = cp_model.CpModel()
        first = _create_room_variables(model, problem(item), item)
        second = _create_room_variables(model, problem(other), other, optional=True)
        context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), {"r": first, "s": second})
        assumption = model.NewBoolVar("diagnostic")
        context._diagnostic_assumption = assumption
        HallwayParallelOverlapConstraint().apply(context, {"horizontal_max_overlap": 4, "vertical_max_overlap": 4})
        assert sum(v.name.startswith("horizontal_") for v in model.Proto().variables) == 2
        model.Add(assumption == int(guard))
        for variables, size in ((first, first_size), (second, second_size)):
            model.Add(variables.x == 0)
            model.Add(variables.y == 0)
            if variables is not second or not absent:
                model.Add(variables.width == size[0])
                model.Add(variables.length == size[1])
        model.Add(second.present == int(not absent))
        status = cp_model.CpSolver().Solve(model)
        assert (status in (cp_model.OPTIMAL, cp_model.FEASIBLE)) == feasible


def test_exact_equality_reification():
    for left, right, expected in ((3, 3, 1), (3, 4, 0), (4, 3, 0)):
        model = cp_model.CpModel()
        context = ModelContext(model, problem(room()), FloorPlanSolverConfig("test", (), ()), {})
        a, b = model.NewIntVar(0, 5, "a"), model.NewIntVar(0, 5, "b")
        equal = _exact_equality_literal(context, a, b, "equal")
        model.Add(a == left)
        model.Add(b == right)
        model.Add(equal == 1 - expected)
        assert cp_model.CpSolver().Solve(model) == cp_model.INFEASIBLE


def test_size_extrema_single_and_multiple_rooms():
    for count, expected_extrema in ((1, 0), (2, 1)):
        model = cp_model.CpModel()
        bedroom = room(room_type=RoomType.BEDROOM)
        bathroom = replace(bedroom, id="b", id_key="b", variable_name="b", room_type=RoomType.BATHROOM)
        items = [bedroom, bathroom]
        if count == 2:
            items.append(replace(bedroom, id="r2", id_key="r2", variable_name="r2"))
        variables = {r.id_key: _create_room_variables(model, problem(r), r) for r in items}
        context = ModelContext(model, problem(bedroom), FloorPlanSolverConfig("test", (), ()), variables)
        penalty = RoomSizeRelationsConstraint().build_penalty(context, {"cross_type_rules": [
            {"compared_type": RoomType.BEDROOM, "reference_type": RoomType.BATHROOM, "max_ratio": 1}
        ], "same_type_rules": []})
        assert sum(v.name.startswith("size_extreme") for v in model.Proto().variables) == expected_extrema
        for v in variables.values():
            model.Add(v.width == 4)
            model.Add(v.length == 4)
        solver = cp_model.CpSolver()
        assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        assert solver.Value(penalty) == 0


def test_soft_relation_mandatory_and_optional_penalty():
    for policy in ("and", "or"):
        for optional, present, expected in ((False, 1, 10000), (True, 1, 10000), (True, 0, 0)):
            source = room()
            target = replace(source, id="s", id_key="s", variable_name="s")
            relation = PreparedRelation("r", "r", ("s",), ("s",), policy, "soft")
            prepared = replace(problem(source), rooms=(source, target), relations=(relation,))
            model = cp_model.CpModel()
            first = _create_room_variables(model, prepared, source, optional=optional)
            second = _create_room_variables(model, prepared, target)
            context = ModelContext(model, prepared, FloorPlanSolverConfig("test", (), ()), {"r": first, "s": second})
            penalty = SoftRoomRelationsConstraint().build_penalty(context, {"minimum_overlap": 2})
            assert any(v.name.startswith("soft_relation_miss") for v in model.Proto().variables) == optional
            model.Add(first.present == present)
            model.Add(first.x == 0)
            model.Add(first.y == 0)
            model.Add(second.x == 12)
            model.Add(second.y == 12)
            if present:
                model.Add(first.width == 4)
                model.Add(first.length == 4)
            model.Add(second.width == 4)
            model.Add(second.length == 4)
            model.Minimize(penalty)
            solver = cp_model.CpSolver()
            assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            assert solver.Value(penalty) == expected


def test_zoning_edges_boundaries_reuse_and_guard():
    item = room()
    prepared = replace(problem(item), floor=PreparedFloor(30, 30))
    for prohibited, x, y, optional, present, guard, expected in (
        ([0], 3, 3, False, 1, 1, False),
        ([0], 8, 3, False, 1, 1, True),
        ([1], 8, 3, False, 1, 1, False),
        ([4], 8, 8, False, 1, 1, False),
        ([4], 18, 8, False, 1, 1, True),
        ([0, 1, 2], 3, 3, False, 1, 1, False),
        ([0, 3, 6], 8, 3, False, 1, 1, True),
        ([0], 3, 3, False, 1, 0, True),
        ([0], 0, 0, True, 0, 1, True),
    ):
        model = cp_model.CpModel()
        variables = _create_room_variables(model, prepared, item, optional)
        context = ModelContext(model, prepared, FloorPlanSolverConfig("test", (), ()), {"r": variables})
        guard_var = model.NewBoolVar("guard")
        context._diagnostic_assumption = guard_var
        RoomZoningConstraint().apply(context, {"rules": [{"room_type": "hallway", "prohibited": prohibited}]})
        model.Add(guard_var == guard)
        model.Add(variables.present == present)
        model.Add(variables.x == x)
        model.Add(variables.y == y)
        if present:
            model.Add(variables.width == 4)
            model.Add(variables.length == 4)
        status = cp_model.CpSolver().Solve(model)
        assert (status in (cp_model.OPTIMAL, cp_model.FEASIBLE)) == expected

    model = cp_model.CpModel()
    variables = _create_room_variables(model, prepared, item)
    context = ModelContext(model, prepared, FloorPlanSolverConfig("test", (), ()), {"r": variables})
    RoomZoningConstraint().apply(context, {"rules": [{"room_type": "hallway", "prohibited": [0, 1]}]})
    assert sum(v.name.startswith("zone_outside") for v in model.Proto().variables) == 4


def test_exposure_hard_soft_optional_and_diagnostics():
    for policy, optional, present, guard, soft, expected in (
        ("all", False, 1, 1, False, False),
        ("all", False, 1, 0, False, True),
        ("all", True, 0, 1, False, True),
        ("at_least", True, 0, 1, False, False),
        ("at_least", True, 0, 0, False, True),
        ("all", False, 1, 1, True, 10000),
        ("all", True, 0, 1, True, 0),
    ):
        item = room()
        model = cp_model.CpModel()
        variables = _create_room_variables(model, problem(item), item, optional)
        context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), {"r": variables})
        assumption = model.NewBoolVar("guard")
        context._diagnostic_assumption = assumption
        model.Add(assumption == guard)
        model.Add(variables.present == present)
        rule = {"id": "front", "room_types": [RoomType.HALLWAY],
                "match": {"policy": policy, "count": 1},
                "requirement": {"side": "front", "coverage": "no_exposure"}}
        if soft:
            penalty = SoftExteriorWallExposure().build_penalty(context, {"rules": [rule]})
        else:
            apply_rules(context, {"rules": [rule]}, "exposure")
        solver = cp_model.CpSolver()
        status = solver.Solve(model)
        if soft:
            assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            assert solver.Value(penalty) == expected
        else:
            assert (status in (cp_model.OPTIMAL, cp_model.FEASIBLE)) == expected

    for policy, rooms, expected in (("all", False, True), ("at_least", False, False),
                                    ("at_least", True, True)):
        item = room()
        model = cp_model.CpModel()
        variables = {"r": _create_room_variables(model, problem(item), item)} if rooms else {}
        context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), variables)
        rule = {"id": "front", "room_types": [RoomType.HALLWAY],
                "match": {"policy": policy, "count": 1},
                "requirement": {"side": "front", "coverage": "full_wall"}}
        apply_rules(context, {"rules": [rule]}, "exposure")
        status = cp_model.CpSolver().Solve(model)
        assert (status in (cp_model.OPTIMAL, cp_model.FEASIBLE)) == expected


def test_shared_wall_absence_reuse_and_single_option():
    for count, optional, present in ((2, False, 1), (4, False, 1), (2, True, 0)):
        item = room()
        model = cp_model.CpModel()
        variables = _create_room_variables(model, problem(item), item, optional)
        context = ModelContext(model, problem(item), FloorPlanSolverConfig("test", (), ()), {"r": variables})
        rule = {"room_types": [RoomType.HALLWAY], "minimum_shared_sides": count, "arrangement": "any"}
        penalty = SoftFullySharedWallConstraint().build_penalty(context, {"rules": [rule]})
        assert sum(v.name.startswith("shared_wall_absent") for v in model.Proto().variables) == 4
        assert sum(v.name.startswith("shared_wall_best") for v in model.Proto().variables) == (count != 4)
        model.Add(variables.present == present)
        solver = cp_model.CpSolver()
        assert solver.Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        assert solver.Value(penalty) == (10000 if present else 0)
