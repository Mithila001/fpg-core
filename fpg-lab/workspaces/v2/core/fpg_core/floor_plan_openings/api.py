from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from ..geometry_analysis import WallAnalysisConfig, WallAnalysisError, analyze_wall_topology
from .config import (
    DimensionConfig,
    FeaturePolicy,
    FloorPlanOpeningsConfig,
    GeometryConfig,
    InteriorDoorConfig,
    InteriorDoorPolicy,
    ObjectiveConfig,
    SolverConfig,
    WindowPolicy,
)
from .contracts import (
    OpeningDiagnostics,
    OpeningGenerationExecution,
    OpeningGenerationRequest,
    OpeningGenerationResult,
    OpeningGenerationStatus,
    OpeningIssue,
)
from .exceptions import (
    OpeningConfigurationError,
    OpeningGenerationError,
    OpeningInputError,
)
from .model import build_opening_model
from .profiles import (
    DEFAULT_OPENING_CONFIG,
    DEFAULT_OPENING_PROFILE,
    OpeningGenerationProfile,
)
from .registry import OpeningFeatureRegistry, create_default_registry
from .runner import solve_opening_model
from .validation import validate_request_floor_plan

__all__ = [
    "DEFAULT_OPENING_CONFIG",
    "DEFAULT_OPENING_PROFILE",
    "DimensionConfig",
    "FeaturePolicy",
    "FloorPlanOpeningsConfig",
    "GeometryConfig",
    "InteriorDoorConfig",
    "InteriorDoorPolicy",
    "ObjectiveConfig",
    "OpeningConfigurationError",
    "OpeningDiagnostics",
    "OpeningFeatureRegistry",
    "OpeningGenerationError",
    "OpeningGenerationExecution",
    "OpeningGenerationProfile",
    "OpeningGenerationRequest",
    "OpeningGenerationResult",
    "OpeningGenerationStatus",
    "OpeningIssue",
    "SolverConfig",
    "WindowPolicy",
    "create_default_registry",
    "generate_openings",
]


def generate_openings(
    request: OpeningGenerationRequest,
    *,
    registry: OpeningFeatureRegistry | None = None,
    include_details: bool = False,
) -> OpeningGenerationExecution:
    """Generate openings on a finalized floor plan without mutating it."""

    if not isinstance(request, OpeningGenerationRequest):
        raise TypeError("request must be an OpeningGenerationRequest instance")
    if not isinstance(include_details, bool):
        raise TypeError("include_details must be a boolean.")

    started_at = perf_counter()
    try:
        validate_request_floor_plan(request.floor_plan, request.config)
        prepared = analyze_wall_topology(
            request.floor_plan,
            WallAnalysisConfig(
                request.config.geometry.coordinate_scale, request.config.geometry.tolerance
            ),
        )
    except (OpeningInputError, WallAnalysisError) as exc:
        result = OpeningGenerationResult(
            status=OpeningGenerationStatus.INVALID_INPUT,
            floor_plan=None,
            profile_name=request.config.name,
            message=str(exc),
        )
        details = (
            OpeningDiagnostics(
                raw_status="INVALID_INPUT",
                issues=(OpeningIssue("invalid_input", str(exc)),),
            )
            if include_details
            else None
        )
        return FeatureExecution(
            result=result,
            details=details,
            metadata=ExecutionMetadata(
                include_details=include_details,
                duration_seconds=perf_counter() - started_at,
            ),
        )
    built = build_opening_model(
        prepared,
        request.config,
        registry or create_default_registry(),
    )
    result, details = solve_opening_model(
        request.floor_plan,
        built,
        request.config,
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
