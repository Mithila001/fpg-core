"""Structured physical geometry contracts for floor-plan quantity work."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from shapely.geometry.base import BaseGeometry

from ..domain import AnalyzedWall, FloorPlan, FloorPlanOpening, RoomId, RoomType
from ..geometry_analysis import WallAnalysisConfig
from .config import FloorPlanQuantitiesConfig


@dataclass(frozen=True, slots=True)
class WallFace:
    id: str
    wall_id: str
    room_id: RoomId | None
    exposure: Literal["interior", "exterior"]
    geometry: BaseGeometry


@dataclass(frozen=True, slots=True)
class OpeningGeometry:
    opening: FloorPlanOpening
    wall_id: str
    face_ids: tuple[str, ...]
    width: float
    bottom: float
    top: float


@dataclass(frozen=True, slots=True)
class WallGeometry:
    wall: AnalyzedWall
    footprint: BaseGeometry


@dataclass(frozen=True, slots=True)
class PhysicalFloorPlanGeometry:
    walls: tuple[WallGeometry, ...]
    wall_faces: tuple[WallFace, ...]
    openings: tuple[OpeningGeometry, ...]
    wall_footprint: BaseGeometry
    floor_level_wall_footprint: BaseGeometry
    room_floor_geometry: dict[RoomId, BaseGeometry]
    building_footprint: BaseGeometry
    wall_height: float
    coordinate_scale: int = 10


@dataclass(frozen=True, slots=True)
class RoomAreaMeasurement:
    room_id: RoomId
    room_type: RoomType
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class RoomTypeAreaMeasurement:
    room_type: RoomType
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class FloorAreaMeasurements:
    original_occupied_area_m2: float
    gross_building_footprint_m2: float
    floor_level_wall_footprint_m2: float
    total_net_usable_area_m2: float
    rooms: tuple[RoomAreaMeasurement, ...]
    by_room_type: tuple[RoomTypeAreaMeasurement, ...]


@dataclass(frozen=True, slots=True)
class WallFaceMeasurement:
    face_id: str
    wall_id: str
    room_id: RoomId | None
    exposure: Literal["interior", "exterior"]
    length_m: float
    gross_area_m2: float
    opening_deduction_m2: float
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class RoomWallSurfaceMeasurement:
    room_id: RoomId
    room_type: RoomType
    gross_area_m2: float
    opening_deduction_m2: float
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class RoomTypeWallSurfaceMeasurement:
    room_type: RoomType
    gross_area_m2: float
    opening_deduction_m2: float
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class WallSurfaceMeasurements:
    gross_area_m2: float
    opening_deduction_m2: float
    net_area_m2: float
    faces: tuple[WallFaceMeasurement, ...]
    by_room: tuple[RoomWallSurfaceMeasurement, ...] = ()
    by_room_type: tuple[RoomTypeWallSurfaceMeasurement, ...] = ()


@dataclass(frozen=True, slots=True)
class WallFaceLengthMeasurement:
    face_id: str
    wall_id: str
    room_id: RoomId | None
    eligible_length_m: float
    opening_deduction_m: float
    net_length_m: float


@dataclass(frozen=True, slots=True)
class WallLengthMeasurements:
    eligible_length_m: float
    opening_deduction_m: float
    net_length_m: float
    faces: tuple[WallFaceLengthMeasurement, ...]


class OpeningCategory(StrEnum):
    MAIN_ENTRANCE_DOOR = "main_entrance_door"
    SECONDARY_ENTRANCE_DOOR = "secondary_entrance_door"
    INTERNAL_ROOM_DOOR = "internal_room_door"
    BATHROOM_DOOR = "bathroom_door"
    CASED_OPENING = "cased_opening"
    GENERAL_WINDOW = "general_window"
    BATHROOM_WINDOW = "bathroom_window"


@dataclass(frozen=True, slots=True)
class OpeningScheduleEntry:
    opening_id: str
    opening_type: str
    purpose: str
    category: OpeningCategory
    connected_room_ids: tuple[RoomId, ...]
    wall_id: str
    face_ids: tuple[str, ...]
    width_m: float
    height_m: float
    sill_height_m: float | None
    area_m2: float


@dataclass(frozen=True, slots=True)
class OpeningScheduleGroup:
    category: OpeningCategory
    width_m: float
    height_m: float
    sill_height_m: float | None
    count: int


@dataclass(frozen=True, slots=True)
class ArchitecturalMeasurements:
    floor_areas: FloorAreaMeasurements
    interior_walls: WallSurfaceMeasurements
    exterior_walls: WallSurfaceMeasurements
    paintable_walls: PaintableWallMeasurements
    openings: tuple[OpeningScheduleEntry, ...]
    opening_counts: tuple[OpeningScheduleGroup, ...]


@dataclass(frozen=True, slots=True)
class RoomPaintableWallMeasurement:
    room_id: RoomId
    room_type: RoomType
    net_area_m2: float


@dataclass(frozen=True, slots=True)
class PaintableWallMeasurements:
    interior_net_area_m2: float
    exterior_net_area_m2: float
    rooms: tuple[RoomPaintableWallMeasurement, ...]


@dataclass(frozen=True, slots=True)
class TileQuantity:
    net_coverage_area_m2: float
    individual_tile_area_m2: float
    required_coverage_area_m2: float
    minimum_tile_count: int
    purchase_tile_count: int
    wastage_fraction: float


@dataclass(frozen=True, slots=True)
class BathroomWallTileQuantity:
    gross_coverage_area_m2: float
    opening_deduction_area_m2: float
    net_coverage_area_m2: float
    individual_tile_area_m2: float
    required_coverage_area_m2: float
    minimum_tile_count: int
    purchase_tile_count: int
    wastage_fraction: float
    faces: tuple[WallFaceMeasurement, ...]


@dataclass(frozen=True, slots=True)
class SkirtingQuantity:
    gross_eligible_length_m: float
    opening_deduction_m: float
    net_required_length_m: float
    purchase_length_m: float
    wastage_fraction: float

    @property
    def net_required_length_ft(self) -> float:
        return self.net_required_length_m / 0.3048

    @property
    def purchase_length_ft(self) -> float:
        return self.purchase_length_m / 0.3048


@dataclass(frozen=True, slots=True)
class MaterialQuantities:
    general_floor_tiles: TileQuantity
    bathroom_floor_tiles: TileQuantity
    bathroom_wall_tiles: BathroomWallTileQuantity
    skirting: SkirtingQuantity


@dataclass(frozen=True, slots=True)
class FloorPlanQuantityRequest:
    floor_plan: FloorPlan
    config: FloorPlanQuantitiesConfig
    wall_analysis_config: WallAnalysisConfig

    def __post_init__(self) -> None:
        if not isinstance(self.floor_plan, FloorPlan):
            raise TypeError("floor_plan must be a FloorPlan")
        if not isinstance(self.config, FloorPlanQuantitiesConfig):
            raise TypeError("config must be a FloorPlanQuantitiesConfig")
        if not isinstance(self.wall_analysis_config, WallAnalysisConfig):
            raise TypeError("wall_analysis_config must be a WallAnalysisConfig")


@dataclass(frozen=True, slots=True)
class FloorPlanQuantityResult:
    physical_geometry: PhysicalFloorPlanGeometry
    measurements: ArchitecturalMeasurements
    materials: MaterialQuantities
