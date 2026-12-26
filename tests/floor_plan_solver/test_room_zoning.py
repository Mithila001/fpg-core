from types import SimpleNamespace

import pytest
from ortools.sat.python import cp_model

from fpg_core.domain import RoomType
from fpg_core.floor_plan_solver import HardConstraintUse, zone_column, zone_row
from fpg_core.floor_plan_solver.constraints.h_room_zoning import RoomZoningConstraint
from fpg_core.floor_plan_solver.exceptions import InvalidProfileError
from fpg_core.floor_plan_solver.model import ModelContext


def feasible(x, y, prohibited, enabled=True, present=True):
    model = cp_model.CpModel()
    room = SimpleNamespace(room=SimpleNamespace(room_type=RoomType.KITCHEN),
                           x=x, y=y, width=2, length=2, present=model.NewBoolVar('present'))
    model.Add(room.present == present)
    context = ModelContext(model, SimpleNamespace(floor=SimpleNamespace(width=9, length=9)),
                           None, {'room': room})
    RoomZoningConstraint().apply(context, {'enabled': enabled, 'rules': [
        {'room_type': 'kitchen', 'prohibited': prohibited}]})
    return cp_model.CpSolver().Solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def test_center_zones_and_boundaries():
    assert zone_row(0) == {0, 1, 2}
    assert zone_column(2) == {2, 5, 8}
    assert not feasible(0, 1, [0, 1, 2])
    assert feasible(0, 2, [0, 1, 2])
    assert not feasible(2, 2, [4])
    assert feasible(5, 2, [4])
    assert feasible(0, 1, [0, 1, 2], enabled=False)
    assert feasible(0, 1, [0, 1, 2], present=False)


def test_reject_all_cells():
    with pytest.raises(InvalidProfileError):
        HardConstraintUse('room_zoning', {'rules': [{'room_type': 'kitchen', 'prohibited': list(range(9))}]})
