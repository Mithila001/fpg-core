"""Stateless public entry point for complete quantity calculations."""

from __future__ import annotations

from ..domain import FloorPlan
from .config import FloorPlanQuantitiesConfig
from .contracts import FloorPlanQuantityRequest, FloorPlanQuantityResult
from .geometry import derive_physical_geometry
from .materials import calculate_material_quantities
from .measurements import measure_architecture


def calculate_quantity_result(request: FloorPlanQuantityRequest) -> FloorPlanQuantityResult:
    """Calculate physical geometry, architectural measurements and materials."""
    if not isinstance(request, FloorPlanQuantityRequest):
        raise TypeError("request must be a FloorPlanQuantityRequest")
    if not isinstance(request.floor_plan, FloorPlan):
        raise TypeError("request.floor_plan must be a FloorPlan")
    if not isinstance(request.config, FloorPlanQuantitiesConfig):
        raise TypeError("request.config must be a FloorPlanQuantitiesConfig")
    geometry = derive_physical_geometry(
        request.floor_plan, request.config, request.wall_analysis_config
    )
    measurements = measure_architecture(request.floor_plan, geometry, request.config)
    room_types = {room.id: room.room_type for room in request.floor_plan.rooms}
    materials = calculate_material_quantities(geometry, room_types, request.config)
    return FloorPlanQuantityResult(geometry, measurements, materials)
