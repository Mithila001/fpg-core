from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .config import (
    ExteriorBoundaryRegularizationConfig,
    ExteriorStepPolicy,
    FloorPlanPostProcessingConfig,
    GridSnapConfig,
    HallwayMergeConfig,
    NumericPolicy,
    PlaceholderRemovalConfig,
    ProcessorUse,
    RectilinearSimplificationConfig,
    VerandaExpansionConfig,
    WallExtensionConfig,
    WallExtensionRule,
)
from .contracts import (
    FloorPlanProcessor,
    PipelineStatus,
    PostProcessingContext,
    PostProcessingDetails,
    PostProcessingExecution,
    PostProcessingRequest,
    PostProcessingResult,
    ProcessingFailure,
    ProcessorExecution,
    ProcessorOutcome,
    ProcessorStatus,
    RepairDiagnostic,
)
from .exceptions import (
    ConfigurationError,
    PostProcessingError,
    ProcessorError,
    RollbackError,
    ValidationError,
)
from .pipeline import run_pipeline
from .profiles import (
    INITIAL_GENERATION_PROFILE,
    create_default_registry,
    decode_post_processing_profile,
)
from .registry import ProcessorRegistry

__all__ = [
    "ExteriorStepPolicy",
    "ExteriorBoundaryRegularizationConfig",
    "ConfigurationError",
    "FloorPlanPostProcessingConfig",
    "FloorPlanProcessor",
    "GridSnapConfig",
    "HallwayMergeConfig",
    "INITIAL_GENERATION_PROFILE",
    "NumericPolicy",
    "PipelineStatus",
    "PlaceholderRemovalConfig",
    "PostProcessingContext",
    "PostProcessingDetails",
    "PostProcessingError",
    "PostProcessingExecution",
    "PostProcessingRequest",
    "PostProcessingResult",
    "ProcessingFailure",
    "ProcessorError",
    "ProcessorExecution",
    "ProcessorOutcome",
    "ProcessorRegistry",
    "ProcessorStatus",
    "ProcessorUse",
    "RepairDiagnostic",
    "RectilinearSimplificationConfig",
    "RollbackError",
    "ValidationError",
    "VerandaExpansionConfig",
    "WallExtensionConfig",
    "WallExtensionRule",
    "create_default_registry",
    "decode_post_processing_profile",
    "post_process_floor_plan",
]


def post_process_floor_plan(
    request: PostProcessingRequest,
    *,
    config: FloorPlanPostProcessingConfig,
    registry: ProcessorRegistry | None = None,
    include_details: bool = False,
) -> PostProcessingExecution:
    """Run one configured post-processing pipeline on a typed floor plan."""

    if not isinstance(request, PostProcessingRequest):
        raise ValidationError("request must be a PostProcessingRequest instance")
    if not isinstance(config, FloorPlanPostProcessingConfig):
        raise ConfigurationError("config must be a FloorPlanPostProcessingConfig instance")
    if registry is not None and not isinstance(registry, ProcessorRegistry):
        raise ConfigurationError("registry must be a ProcessorRegistry instance or None")
    if not isinstance(include_details, bool):
        raise ValidationError("include_details must be a boolean.")

    started_at = perf_counter()
    result, details = run_pipeline(
        request,
        config,
        registry or create_default_registry(),
        include_details=include_details,
    )
    return FeatureExecution(
        result=result,
        details=details,
        metadata=ExecutionMetadata(
            include_details=include_details,
            duration_seconds=perf_counter() - started_at,
        ),
    )
