from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .config import PreprocessingConfig
from .contracts import (
    PreparedGenerationInput,
    PreprocessingExecution,
    PreprocessingReport,
    PreprocessingRequest,
)
from .exceptions import (
    BusinessRuleError,
    ContextValidationError,
    FloorPreparationError,
    FloorPlanPreprocessingError,
    InputValidationError,
    NormalizationError,
    OutputValidationError,
    ReferenceDataError,
    RelationPreparationError,
    RoomPreparationError,
)
from .pipeline import run_pipeline

__all__ = [
    "BusinessRuleError",
    "ContextValidationError",
    "FloorPreparationError",
    "FloorPlanPreprocessingError",
    "InputValidationError",
    "NormalizationError",
    "OutputValidationError",
    "PreparedGenerationInput",
    "PreprocessingConfig",
    "PreprocessingExecution",
    "PreprocessingReport",
    "PreprocessingRequest",
    "ReferenceDataError",
    "RelationPreparationError",
    "RoomPreparationError",
    "prepare_generation_input",
]


def prepare_generation_input(
    request: PreprocessingRequest,
    *,
    config: PreprocessingConfig,
    include_details: bool = False,
) -> PreprocessingExecution:
    """Prepare one trusted generation specification without external side effects.

    With details disabled, the operation returns the essential result only. With details requested, it also returns the
    feature-specific preprocessing report through ``execution.details``.
    """

    if not isinstance(request, PreprocessingRequest):
        raise InputValidationError("request must be a PreprocessingRequest instance.")
    if not isinstance(config, PreprocessingConfig):
        raise ReferenceDataError("config must be a PreprocessingConfig instance.")
    if not isinstance(include_details, bool):
        raise InputValidationError("include_details must be a boolean.")

    started_at = perf_counter()
    result, details = run_pipeline(
        request,
        config,
        collect_details=include_details,
    )
    duration_seconds = perf_counter() - started_at

    return FeatureExecution(
        result=result,
        details=details,
        metadata=ExecutionMetadata(
            include_details=include_details,
            duration_seconds=duration_seconds,
        ),
    )
