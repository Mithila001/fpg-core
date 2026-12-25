from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from .calculator import calculate_quantity_result
from .config import FloorPlanQuantitiesConfig
from .contracts import FloorPlanQuantityRequest, FloorPlanQuantityResult
from .exceptions import FloorPlanQuantityError

__all__ = [
    "FloorPlanQuantityError",
    "FloorPlanQuantitiesConfig",
    "FloorPlanQuantityRequest",
    "FloorPlanQuantityResult",
    "calculate_quantities",
]


def calculate_quantities(
    request: FloorPlanQuantityRequest, *, include_details: bool = False
) -> FeatureExecution[FloorPlanQuantityResult, None]:
    """Calculate essential physical measurements and material quantities."""
    if not isinstance(include_details, bool):
        raise TypeError("include_details must be a boolean")
    started_at = perf_counter()
    result = calculate_quantity_result(request)
    return FeatureExecution(
        result=result,
        details=None,
        metadata=ExecutionMetadata(include_details, perf_counter() - started_at),
    )
