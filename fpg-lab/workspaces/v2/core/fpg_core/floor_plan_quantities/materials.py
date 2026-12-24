"""Fixed material group quantity calculations."""

from __future__ import annotations

from math import ceil

from ..domain import RoomType
from .config import FloorPlanQuantitiesConfig
from .contracts import (
    BathroomWallTileQuantity,
    MaterialQuantities,
    PhysicalFloorPlanGeometry,
    SkirtingQuantity,
    TileQuantity,
)
from .measurements import (
    PROJECT_UNITS_PER_METRE,
    measure_interior_wall_lengths,
    measure_interior_wall_surfaces,
)

_GENERAL_FLOOR_TYPES = frozenset(
    {
        RoomType.LIVING_ROOM,
        RoomType.DINING_ROOM,
        RoomType.BEDROOM,
        RoomType.KITCHEN,
        RoomType.HALLWAY,
    }
)
_BATHROOM_TYPES = frozenset({RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM})


def _tile_quantity(area_m2: float, dimensions, wastage: float) -> TileQuantity:
    tile_area = dimensions.width * dimensions.length / PROJECT_UNITS_PER_METRE**2
    required = area_m2 * (1 + wastage)
    return TileQuantity(
        net_coverage_area_m2=area_m2,
        individual_tile_area_m2=tile_area,
        required_coverage_area_m2=required,
        minimum_tile_count=ceil(area_m2 / tile_area),
        purchase_tile_count=ceil(required / tile_area),
        wastage_fraction=wastage,
    )


def calculate_material_quantities(
    geometry: PhysicalFloorPlanGeometry,
    room_types: dict,
    config: FloorPlanQuantitiesConfig,
) -> MaterialQuantities:
    room_areas = {room_id: area for room_id, area in geometry.room_floor_geometry.items()}
    general_area = sum(
        room_areas[room_id].area / PROJECT_UNITS_PER_METRE**2
        for room_id, room_type in room_types.items()
        if room_type in _GENERAL_FLOOR_TYPES
    )
    bathroom_area = sum(
        room_areas[room_id].area / PROJECT_UNITS_PER_METRE**2
        for room_id, room_type in room_types.items()
        if room_type in _BATHROOM_TYPES
    )
    bathroom_surface = measure_interior_wall_surfaces(
        geometry,
        bottom_height_m=0.0,
        top_height_m=config.bathroom_tiling_height,
        room_types=room_types,
    )
    bathroom_faces = tuple(
        face
        for face in bathroom_surface.faces
        if face.room_id in room_types and room_types[face.room_id] in _BATHROOM_TYPES
    )
    bathroom_gross = sum(face.gross_area_m2 for face in bathroom_faces)
    bathroom_openings = sum(face.opening_deduction_m2 for face in bathroom_faces)
    bathroom_net = bathroom_gross - bathroom_openings
    bathroom_dimensions = config.bathroom_wall_tiles
    bathroom_tile_area = (
        bathroom_dimensions.width * bathroom_dimensions.length / PROJECT_UNITS_PER_METRE**2
    )
    bathroom_required = bathroom_net * (1 + config.bathroom_wall_tile_wastage)

    lengths = measure_interior_wall_lengths(geometry)
    general_faces = tuple(
        face
        for face in lengths.faces
        if face.room_id in room_types and room_types[face.room_id] in _GENERAL_FLOOR_TYPES
    )
    skirting_gross = sum(face.eligible_length_m for face in general_faces)
    skirting_openings = sum(face.opening_deduction_m for face in general_faces)
    skirting_net = skirting_gross - skirting_openings

    return MaterialQuantities(
        general_floor_tiles=_tile_quantity(
            general_area, config.general_floor_tiles, config.general_floor_tile_wastage
        ),
        bathroom_floor_tiles=_tile_quantity(
            bathroom_area, config.bathroom_floor_tiles, config.bathroom_floor_tile_wastage
        ),
        bathroom_wall_tiles=BathroomWallTileQuantity(
            gross_coverage_area_m2=bathroom_gross,
            opening_deduction_area_m2=bathroom_openings,
            net_coverage_area_m2=bathroom_net,
            individual_tile_area_m2=bathroom_tile_area,
            required_coverage_area_m2=bathroom_required,
            minimum_tile_count=ceil(bathroom_net / bathroom_tile_area),
            purchase_tile_count=ceil(bathroom_required / bathroom_tile_area),
            wastage_fraction=config.bathroom_wall_tile_wastage,
            faces=bathroom_faces,
        ),
        skirting=SkirtingQuantity(
            gross_eligible_length_m=skirting_gross,
            opening_deduction_m=skirting_openings,
            net_required_length_m=skirting_net,
            purchase_length_m=skirting_net * (1 + config.skirting_wastage),
            wastage_fraction=config.skirting_wastage,
        ),
    )
