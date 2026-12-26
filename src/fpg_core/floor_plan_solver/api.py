# src/fpg_core/floor_plan_solver/api.py
from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .builder import build_model
from .config import (
    FloorPlanSolverConfig,
    HardConstraintUse,
    PreparationConfig,
    SeedPolicy,
    SeedSource,
    SoftConstraintUse,
    SolverConfig,
)
from .constraints.defaults import build_default_registry
from .constraints.registry import ConstraintRegistry
from .contracts import (
    FloorPlanSolveExecution,
    FloorPlanSolveRequest,
    FloorPlanSolveResult,
    InfeasibilityAnalysis,
    RoomPlacementHint,
    SolverDiagnostics,
    SolverStatus,
)
from .diagnostics import analyze_infeasibility
from .exceptions import (
    FloorPlanSolverError,
    InvalidProfileError,
    InvalidSolverModelError,
    InvalidSpecificationError,
)
from .preparation import prepare_problem
from .profiles import (
    DEFAULT_PROFILES,
    INITIAL_GENERATION_PROFILE,
    REFINEMENT_A_PROFILE,
    REFINEMENT_B_PROFILE,
    DefaultProfileSettings,
    GenerationProfile,
    ProfileCatalog,
    build_default_profiles,
)
from .runner import solve_built_model

__all__ = [
    "ConstraintRegistry",
    "DEFAULT_PROFILES",
    "DefaultProfileSettings",
    "FloorPlanSolveExecution",
    "FloorPlanSolveRequest",
    "FloorPlanSolveResult",
    "FloorPlanSolver",
    "FloorPlanSolverConfig",
    "FloorPlanSolverError",
    "InvalidProfileError",
    "InvalidSpecificationError",
    "InvalidSolverModelError",
    "GenerationProfile",
    "HardConstraintUse",
    "INITIAL_GENERATION_PROFILE",
    "PreparationConfig",
    "ProfileCatalog",
    "REFINEMENT_A_PROFILE",
    "REFINEMENT_B_PROFILE",
    "RoomPlacementHint",
    "SeedPolicy",
    "SeedSource",
    "SoftConstraintUse",
    "SolverConfig",
    "SolverDiagnostics",
    "SolverStatus",
    "InfeasibilityAnalysis",
    "analyze_infeasibility",
    "build_default_profiles",
    "generate_floor_plan",
]


class FloorPlanSolver:
    """Small application service that owns one generic CP-SAT pipeline."""

    def __init__(self, registry: ConstraintRegistry | None = None) -> None:
        self._registry = registry or build_default_registry()

    @property
    def registry(self) -> ConstraintRegistry:
        return self._registry

    def solve(
        self,
        request: FloorPlanSolveRequest,
        *,
        config: FloorPlanSolverConfig,
        include_details: bool = False,
    ) -> FloorPlanSolveExecution:
        if not isinstance(request, FloorPlanSolveRequest):
            raise InvalidSpecificationError("request must be a FloorPlanSolveRequest instance")
        if not isinstance(config, FloorPlanSolverConfig):
            raise InvalidProfileError("config must be a FloorPlanSolverConfig instance")
        if not isinstance(include_details, bool):
            raise InvalidSpecificationError("include_details must be a boolean.")

        started_at = perf_counter()
        self._registry.validate_config(config)
        problem = prepare_problem(request, config)
        built = build_model(problem, config, self._registry)
        result, details = solve_built_model(
            built,
            config,
            collect_details=include_details,
        )
        return FeatureExecution(
            result=result,
            details=details,
            metadata=ExecutionMetadata(
                include_details=include_details,
                duration_seconds=perf_counter() - started_at,
            ),
        )


def generate_floor_plan(
    request: FloorPlanSolveRequest,
    *,
    config: FloorPlanSolverConfig,
    registry: ConstraintRegistry | None = None,
    include_details: bool = False,
) -> FloorPlanSolveExecution:
    return FloorPlanSolver(registry=registry).solve(
        request, config=config, include_details=include_details
    )
