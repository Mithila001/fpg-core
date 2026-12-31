from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from infrastructure.ai_communication import create_task_context
from infrastructure.ai_communication.derived import get_area_budget, get_room_dimensions
from infrastructure.evaluation import load_policy_file, parse_requirements_toml
from infrastructure.evaluation.domain import Point2, Polygon2


ROOT = Path(__file__).resolve().parents[1]


def _context(*, boundary=None):
    policy = load_policy_file(ROOT / "configuration.default.toml")
    requirements = parse_requirements_toml((ROOT / "requirements.average.toml").read_text(encoding="utf-8"))
    if boundary is not None:
        requirements = replace(requirements, buildable=Polygon2(tuple(Point2(Decimal(x), Decimal(y)) for x, y in boundary)))
    return create_task_context(requirements, policy)


def test_area_budget_uses_irregular_polygon_area_and_reports_necessary_condition():
    context = _context(boundary=((0, 0), (100, 0), (100, 50), (50, 50), (50, 100), (0, 100)))
    response = get_area_budget(context)
    assert response.status.value == "ok"
    assert response.data["buildable_area"] == Decimal("7500.0")
    assert "configured_max_occupied_area" not in response.data
    assert response.data["geometric_feasibility"] == "not_established"


def test_dimension_assistance_returns_grid_aligned_valid_area_pair():
    response = get_room_dimensions(_context(), "bedroom_1", fixed_width=25, target_area=1200)
    assert response.status.value == "ok"
    assert response.data["valid_rectangular_combinations"]
    assert all(item["width"] * item["length"] >= 1100 for item in response.data["valid_rectangular_combinations"])
    assert all(1100 <= item["area"] <= 1500 for item in response.data["valid_rectangular_combinations"])


def test_dimension_assistance_rejects_ambiguous_target_and_fixed_pair():
    response = get_room_dimensions(_context(), "bedroom_1", fixed_width=25, fixed_length=48, target_area=1200)
    assert response.status.value == "invalid_input"
    assert response.error.code == "invalid_input"
    assert response.error.fields == ("target_area",)


def test_area_budget_reports_infeasibility_and_target_resource_limit():
    context = _context(boundary=((0, 0), (100, 0), (100, 50), (0, 50)))
    response = get_area_budget(context, targets=[100] * 9)
    assert response.status.value == "resource_limit"
    assert response.error.code == "target_limit"
    budget = get_area_budget(context)
    assert budget.data["necessary_area_condition"] == "infeasible"
    assert budget.data["geometric_feasibility"] == "not_established"
