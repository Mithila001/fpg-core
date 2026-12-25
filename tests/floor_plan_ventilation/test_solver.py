from fpg_core.floor_plan_ventilation import OpeningCategory, PressureSolverConfig, WindDirection
from fpg_core.floor_plan_ventilation.contracts import AirflowConnection
from fpg_core.floor_plan_ventilation.solver import _solve_component


def _connection(connection_id, start, end):
    return AirflowConnection(
        connection_id, start, end, OpeningCategory.GENERAL_WINDOW, None,
        1.0, 1.0, 1.0, 1.0, 1.0, None, None, 0,
        WindDirection.FRONT, None,
    )


def test_pressure_solver_handles_uneven_connection_conductance():
    connections = (
        _connection("exterior-a", "exterior:front", "room:a"),
        _connection("internal", "room:a", "room:b"),
        _connection("b-exterior", "room:b", "exterior:back"),
    )
    solved, _, residuals, failure = _solve_component(
        ("exterior:back", "exterior:front", "room:a", "room:b"),
        ("room:a", "room:b"),
        connections,
        {"exterior:front": 100.0, "exterior:back": 0.0},
        {"exterior-a": 1e-3, "internal": 1e3, "b-exterior": 1e-3},
        PressureSolverConfig(),
    )

    assert failure is None
    assert solved is not None
    assert residuals is not None
    assert max(abs(value) for value in residuals.values()) <= 1e-4


def test_pressure_solver_returns_last_residual_when_iteration_limit_is_reached():
    connections = (
        _connection("exterior-a", "exterior:front", "room:a"),
        _connection("internal", "room:a", "room:b"),
        _connection("b-exterior", "room:b", "exterior:back"),
    )
    solved, _, residuals, failure = _solve_component(
        ("exterior:back", "exterior:front", "room:a", "room:b"),
        ("room:a", "room:b"),
        connections,
        {"exterior:front": 100.0, "exterior:back": 0.0},
        {"exterior-a": 1.0, "internal": 1.0, "b-exterior": 1.0},
        PressureSolverConfig(max_iterations=1),
    )

    assert solved is None
    assert failure == "maximum_iterations"
    assert residuals is not None
    assert max(abs(value) for value in residuals.values()) > 0
