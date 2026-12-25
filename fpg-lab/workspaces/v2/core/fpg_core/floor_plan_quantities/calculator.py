"""Stateless public entry point for complete quantity calculations."""

from __future__ import annotations

from ..domain import FloorPlan
from .config import FloorPlanQuantitiesConfig
from ..geometry_analysis import WallAnalysisConfig
from .contracts import FloorPlanQuantityRequest, FloorPlanQuantityResult
from .geometry import derive_physical_geometry
from .materials import calculate_material_quantities
from .measurements import measure_architecture
from .exceptions import FloorPlanQuantityConfigurationError


def calculate_quantity_result(
    request: FloorPlanQuantityRequest,
    config: FloorPlanQuantitiesConfig,
    wall_analysis_config: WallAnalysisConfig,
) -> FloorPlanQuantityResult:
    """Calculate physical geometry, architectural measurements and materials."""
    if not isinstance(request, FloorPlanQuantityRequest):
        raise TypeError("request must be a FloorPlanQuantityRequest")
    if not isinstance(request.floor_plan, FloorPlan):
        raise TypeError("request.floor_plan must be a FloorPlan")
    if not isinstance(config, FloorPlanQuantitiesConfig):
        raise FloorPlanQuantityConfigurationError("config must be a FloorPlanQuantitiesConfig")
    if not isinstance(wall_analysis_config, WallAnalysisConfig):
        raise FloorPlanQuantityConfigurationError("wall_analysis_config must be a WallAnalysisConfig")
    geometry = derive_physical_geometry(
        request.floor_plan, config, wall_analysis_config
    )
    measurements = measure_architecture(request.floor_plan, geometry, config)
    room_types = {room.id: room.room_type for room in request.floor_plan.rooms}
    materials = calculate_material_quantities(geometry, room_types, config)
    return FloorPlanQuantityResult(geometry, measurements, materials)
