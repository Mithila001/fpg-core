"""Shared physical geometry measurements, independent of feature policy."""

from .wall_analysis import analyze_wall_topology
from .wall_config import WallAnalysisConfig, WallAnalysisError

from .api import (
    DirectionalExposure,
    ExteriorProfile,
    ExteriorWallSegment,
    ExteriorWallStep,
    Recess,
    RoomShapeMeasurements,
    Section,
    boundary_distance,
    detect_recesses,
    detect_voids,
    directional_exposure,
    exterior_profile,
    exterior_profiles,
    is_rectilinear,
    lines,
    measure_room_shape,
    occupied_footprint,
    polygons,
    room_polygon,
    shared_boundary,
)
from .traffic import WalkingNavigation, WalkingRoute

__all__ = [
    "analyze_wall_topology",
    "WallAnalysisConfig",
    "WallAnalysisError",
    "WalkingNavigation",
    "WalkingRoute",
    "DirectionalExposure",
    "RoomShapeMeasurements",
    "directional_exposure",
    "measure_room_shape",
    "ExteriorProfile",
    "ExteriorWallSegment",
    "ExteriorWallStep",
    "exterior_profile",
    "exterior_profiles",
    "Recess",
    "Section",
    "boundary_distance",
    "detect_recesses",
    "detect_voids",
    "is_rectilinear",
    "lines",
    "occupied_footprint",
    "polygons",
    "room_polygon",
    "shared_boundary",
]
