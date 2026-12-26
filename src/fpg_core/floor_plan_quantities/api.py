from __future__ import annotations

from time import perf_counter

from ..domain import ExecutionMetadata, FeatureExecution
from ..geometry_analysis import WallAnalysisConfig
from .calculator import calculate_quantity_result
from .config import FloorPlanQuantitiesConfig
from .contracts import FloorPlanQuantityRequest, FloorPlanQuantityResult
from .exceptions import FloorPlanQuantityConfigurationError, FloorPlanQuantityError

__all__ = [
    "FloorPlanQuantityError",
    "FloorPlanQuantityConfigurationError",
    "FloorPlanQuantitiesConfig",
    "FloorPlanQuantityRequest",
    "FloorPlanQuantityResult",
    "calculate_quantities",
]


def calculate_quantities(
    request: FloorPlanQuantityRequest,
    *,
    config: FloorPlanQuantitiesConfig,
    wall_analysis_config: WallAnalysisConfig,
    include_details: bool = False,
) -> FeatureExecution[FloorPlanQuantityResult, None]:
    """Calculate essential physical measurements and material quantities."""
    if not isinstance(request, FloorPlanQuantityRequest):
        raise FloorPlanQuantityError("request must be a FloorPlanQuantityRequest")
    if not isinstance(config, FloorPlanQuantitiesConfig):
        raise FloorPlanQuantityConfigurationError("config must be a FloorPlanQuantitiesConfig")
    if not isinstance(wall_analysis_config, WallAnalysisConfig):
        raise FloorPlanQuantityConfigurationError("wall_analysis_config must be a WallAnalysisConfig")
    if not isinstance(include_details, bool):
        raise FloorPlanQuantityError("include_details must be a boolean")
    started_at = perf_counter()
    result = calculate_quantity_result(request, config, wall_analysis_config)
    return FeatureExecution(
        result=result,
        details=None,
        metadata=ExecutionMetadata(include_details, perf_counter() - started_at),
    )
