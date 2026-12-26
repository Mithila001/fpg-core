from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from ..geometry_analysis import (
    WallAnalysisConfig,
    WallAnalysisError,
    analyze_wall_topology,
)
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
    OpeningExtractionError,
    OpeningGenerationError,
    OpeningInputError,
    OpeningModelError,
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
    "OpeningExtractionError",
    "OpeningInputError",
    "OpeningModelError",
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
    config: FloorPlanOpeningsConfig,
    registry: OpeningFeatureRegistry | None = None,
    include_details: bool = False,
) -> OpeningGenerationExecution:
    """Generate openings on a finalized floor plan without mutating it."""

    if not isinstance(request, OpeningGenerationRequest):
        raise OpeningInputError("request must be an OpeningGenerationRequest instance")
    if not isinstance(config, FloorPlanOpeningsConfig):
        raise OpeningConfigurationError("config must be a FloorPlanOpeningsConfig instance")
    if registry is not None and not isinstance(registry, OpeningFeatureRegistry):
        raise OpeningConfigurationError("registry must be an OpeningFeatureRegistry instance or None")
    if not isinstance(include_details, bool):
        raise OpeningInputError("include_details must be a boolean.")

    started_at = perf_counter()
    try:
        validate_request_floor_plan(request.floor_plan, config)
        prepared = analyze_wall_topology(
            request.floor_plan,
            WallAnalysisConfig(
                config.geometry.coordinate_scale, config.geometry.tolerance
            ),
        )
    except OpeningInputError:
        raise
    except WallAnalysisError as exc:
        raise OpeningInputError(f"floor plan wall analysis failed: {exc}") from exc
    built = build_opening_model(
        prepared,
        config,
        registry or create_default_registry(),
    )
    result, details = solve_opening_model(
        request.floor_plan,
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
