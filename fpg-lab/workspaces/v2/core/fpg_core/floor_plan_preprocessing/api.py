from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .contracts import PreprocessingExecution, PreprocessingInput
from .pipeline import run_pipeline

__all__ = [
    "prepare_generation_input",
]


def prepare_generation_input(
    input: PreprocessingInput,
    *,
    include_details: bool = False,
) -> PreprocessingExecution:
    """Prepare one trusted generation specification without external side effects.

    PRODUCTION returns only the normal result. DEBUG additionally returns the
    feature-specific preprocessing report through ``execution.details``.
    """

    if not isinstance(include_details, bool):
        raise TypeError("include_details must be a boolean.")

    started_at = perf_counter()
    result, details = run_pipeline(
        input,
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
