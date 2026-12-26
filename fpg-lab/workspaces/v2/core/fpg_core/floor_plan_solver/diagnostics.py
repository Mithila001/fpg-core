"""On-demand assumption analysis, separate from the normal optimizing solve."""
from __future__ import annotations

import math

from ortools.sat.python import cp_model

from .builder import build_base_context
from .config import FloorPlanSolverConfig
from .constraints.defaults import build_default_registry
from .constraints.registry import ConstraintRegistry
from .contracts import FloorPlanSolveRequest, InfeasibilityAnalysis, SolverStatus
from .exceptions import InvalidProfileError, InvalidSpecificationError
from .preparation import prepare_problem
from .runner import _map_status


def analyze_infeasibility(
    request: FloorPlanSolveRequest,
    *,
    config: FloorPlanSolverConfig,
    registry: ConstraintRegistry | None = None,
    max_time_seconds: float = 30.0,
) -> InfeasibilityAnalysis:
    """Find a sufficient conflicting group of configured hard constraints.

    Structural geometry, room domains and seed tolerances remain enforced.
    No soft penalty or optimization objective is constructed. Custom constraints
    must explicitly opt in to assumption support; others remain always enforced.
    """
    if not isinstance(request, FloorPlanSolveRequest):
        raise InvalidSpecificationError("request must be a FloorPlanSolveRequest instance")
    if not isinstance(config, FloorPlanSolverConfig):
        raise InvalidProfileError("config must be a FloorPlanSolverConfig instance")
    if (
        type(max_time_seconds) not in (int, float)
        or not math.isfinite(max_time_seconds)
        or max_time_seconds <= 0
    ):
        raise InvalidSpecificationError("Diagnostic time limit must be positive and finite")
    if registry is not None and not isinstance(registry, ConstraintRegistry):
        raise InvalidProfileError("registry must be a ConstraintRegistry instance or None")
    registry = registry or build_default_registry()
    registry.validate_config(config)
    context = build_base_context(prepare_problem(request, config), config)
    model = context.model
    assumptions: dict[int, str] = {}
    always_enforced = []
    for use in config.hard_constraints:
        constraint = registry.get_hard(use.key)
        # A subclass overriding apply() must explicitly declare support.
        if type(constraint).__dict__.get("supports_assumptions") is True:
            literal = model.NewBoolVar(f"diagnose_{use.key}")
            model.AddAssumption(literal)
            assumptions[literal.Index()] = use.key
            context._diagnostic_assumption = literal
        else:
            always_enforced.append(use.key)
        try:
            constraint.apply(context, use.settings)
        finally:
            context._diagnostic_assumption = None

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = float(max_time_seconds)
    solver.parameters.cp_model_presolve = config.solver.cp_model_presolve
    if config.solver.random_seed is not None:
        solver.parameters.random_seed = config.solver.random_seed
    status = _map_status(solver.Solve(model))
    conflicts: tuple[str, ...] = ()
    if status is SolverStatus.INFEASIBLE:
        core = set(solver.SufficientAssumptionsForInfeasibility())
        conflicts = tuple(key for index, key in assumptions.items() if index in core)
        if core - assumptions.keys():
            raise RuntimeError("Solver returned an unrecognized assumption literal")
        message = (
            "The listed hard constraint groups are sufficient for infeasibility "
            "together with the always-enforced model; the set need not be minimal or unique."
            if conflicts else
            "The always-enforced model is infeasible without any assumed hard constraint groups."
        )
    elif status.has_solution:
        message = (
            "The hard-only diagnostic model is feasible. If normal generation was "
            "infeasible, investigate soft-penalty encodings or other model differences."
        )
    else:
        message = "Diagnostic search ended without a proof; no conflict group is established."

    return InfeasibilityAnalysis(
        status=status,
        conflicting_constraints=conflicts,
        assumed_constraints=tuple(assumptions.values()),
        always_enforced_constraints=tuple(always_enforced),
        wall_time_seconds=solver.WallTime(),
        message=message,
    )
