from ortools.sat.python import cp_model

from fpg_core.floor_plan_solver.runner import _FirstSolutionTime


def test_first_solution_time():
    model = cp_model.CpModel()
    model.NewBoolVar('x')
    solver = cp_model.CpSolver()
    callback = _FirstSolutionTime()
    solver.Solve(model, callback)
    assert callback.first_feasible_seconds is not None
    assert 0 <= callback.first_feasible_seconds <= solver.WallTime()
    model.AddBoolOr([])
    callback = _FirstSolutionTime()
    solver.Solve(model, callback)
    assert callback.first_feasible_seconds is None
