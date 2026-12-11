from itertools import count
from types import SimpleNamespace

import pytest
from ortools.sat.python import cp_model

from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver import FloorPlanSolver
from fpg_core.floor_plan_solver.exceptions import InvalidProfileError


def make_context(rooms):
    model = cp_model.CpModel()
    counter = count()
    return SimpleNamespace(
        model=model,
        room_variables={
            i: SimpleNamespace(
                room=SimpleNamespace(room_type=kind),
                width=model.NewConstant(width),
                length=model.NewConstant(length),
                present=model.NewBoolVar(f"present_{i}"),
            )
            for i, (kind, width, length, _) in enumerate(rooms)
        },
        new_name=lambda name: f"{name}_{next(counter)}",
    )


def evaluate(rooms, axis):
    context = make_context(rooms)
    for variable, (_, _, _, present) in zip(context.room_variables.values(), rooms, strict=True):
        context.model.Add(variable.present == int(present))
    constraint = FloorPlanSolver().registry.get_soft("room_orientation")
    penalty = constraint.build_penalty(
        context, {"room_types": (RoomType.VERANDA,), "preferred_axis": axis}
    )
    solver = cp_model.CpSolver()
    assert solver.Solve(context.model) == cp_model.OPTIMAL
    return penalty if isinstance(penalty, int) else solver.Value(penalty)


@pytest.mark.parametrize("width,length,axis,expected", [
    (30, 15, "x", 0),
    (15, 30, "x", 10_000),
    (15, 30, "y", 0),
    (30, 15, "y", 10_000),
    (20, 20, "x", 0),
])
def test_orientation_penalty(width, length, axis, expected):
    # Even the undesired orientation must remain feasible.
    assert evaluate([(RoomType.VERANDA, width, length, True)], axis) == expected


def test_absent_rooms_and_aggregation():
    assert evaluate([(RoomType.VERANDA, 15, 30, False)], "x") == 0
    assert evaluate([(RoomType.BEDROOM, 15, 30, True)], "x") == 0
    assert evaluate([
        (RoomType.VERANDA, 30, 15, True),
        (RoomType.VERANDA, 15, 30, True),
    ], "x") == 5000


@pytest.mark.parametrize("axis,expected_width", [("x", 30), ("y", 15)])
def test_solver_prefers_requested_axis(axis, expected_width):
    context = make_context([])
    model = context.model
    width = model.NewIntVar(15, 30, "width")
    length = model.NewIntVar(15, 30, "length")
    present = model.NewBoolVar("present")
    model.Add(present == 1)
    model.AddAllowedAssignments([width, length], [(30, 15), (15, 30)])
    context.room_variables[0] = SimpleNamespace(
        room=SimpleNamespace(room_type=RoomType.VERANDA),
        width=width, length=length, present=present,
    )
    penalty = FloorPlanSolver().registry.get_soft("room_orientation").build_penalty(
        context, {"room_types": (RoomType.VERANDA,), "preferred_axis": axis}
    )
    model.Minimize(penalty)
    solver = cp_model.CpSolver()
    assert solver.Solve(model) == cp_model.OPTIMAL
    assert solver.Value(width) == expected_width


@pytest.mark.parametrize("settings", [
    {"room_types": (), "preferred_axis": "x"},
    {"room_types": (RoomType.VERANDA,), "preferred_axis": "z"},
    {"room_types": (RoomType.VERANDA,), "preferred_axis": "x", "extra": True},
])
def test_invalid_settings(settings):
    constraint = FloorPlanSolver().registry.get_soft("room_orientation")
    with pytest.raises(InvalidProfileError):
        constraint.build_penalty(make_context([]), settings)
