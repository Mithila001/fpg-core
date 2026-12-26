"""Architectural measurements over Phase 1 physical geometry."""

from __future__ import annotations

from collections import defaultdict
from math import isfinite

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from ..domain import (
    FloorPlan,
    OpeningPurpose,
    OpeningType,
    RoomId,
    RoomType,
    WallOrientation,
)
from .config import FloorPlanQuantitiesConfig
from .contracts import (
    ArchitecturalMeasurements,
    FloorAreaMeasurements,
    OpeningCategory,
    OpeningScheduleEntry,
    OpeningScheduleGroup,
    PaintableWallMeasurements,
    PhysicalFloorPlanGeometry,
    RoomAreaMeasurement,
    RoomPaintableWallMeasurement,
    RoomTypeAreaMeasurement,
    RoomTypeWallSurfaceMeasurement,
    RoomWallSurfaceMeasurement,
    WallFaceLengthMeasurement,
    WallFaceMeasurement,
    WallLengthMeasurements,
    WallSurfaceMeasurements,
)

PROJECT_UNITS_PER_METRE = 10.0


def _merge_intervals(intervals: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    result: list[list[float]] = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return tuple((start, end) for start, end in result)


def _line_parts(geometry: BaseGeometry):
    if geometry.geom_type == "LineString":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from _line_parts(part)


def _face_intervals(face, orientation: WallOrientation) -> tuple[tuple[float, float], ...]:
    intervals = []
    axis = 0 if orientation is WallOrientation.HORIZONTAL else 1
    for line in _line_parts(face.geometry):
        coordinates = [point[axis] for point in line.coords]
        if coordinates:
            intervals.append((min(coordinates), max(coordinates)))
    return _merge_intervals(intervals)


def _opening_axis_interval(opening, wall) -> tuple[float, float]:
    values = (
        (opening.start.x, opening.end.x)
        if wall.orientation is WallOrientation.HORIZONTAL
        else (opening.start.y, opening.end.y)
    )
    return min(values), max(values)


def _opening_category(item, room_types: dict) -> OpeningCategory:
    opening = item.opening
    if opening.purpose is OpeningPurpose.CASED_OPENING:
        return OpeningCategory.CASED_OPENING
    if opening.purpose is OpeningPurpose.MAIN_ENTRANCE:
        return OpeningCategory.MAIN_ENTRANCE_DOOR
    if opening.purpose is OpeningPurpose.SECONDARY_ENTRANCE:
        return OpeningCategory.SECONDARY_ENTRANCE_DOOR
    bathroom = any(
        room_types.get(room_id) in (RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM)
        for room_id in opening.connected_room_ids
    )
    if opening.opening_type is OpeningType.WINDOW:
        return OpeningCategory.BATHROOM_WINDOW if bathroom else OpeningCategory.GENERAL_WINDOW
    return OpeningCategory.BATHROOM_DOOR if bathroom else OpeningCategory.INTERNAL_ROOM_DOOR


def _schedule(
    geometry: PhysicalFloorPlanGeometry, room_types: dict
) -> tuple[tuple[OpeningScheduleEntry, ...], tuple[OpeningScheduleGroup, ...]]:
    entries = []
    counts: dict[tuple[OpeningCategory, float, float, float | None], int] = defaultdict(int)
    for item in geometry.openings:
        opening = item.opening
        width = item.width / PROJECT_UNITS_PER_METRE
        height = item.top - item.bottom
        sill = item.bottom if opening.opening_type is OpeningType.WINDOW else None
        category = _opening_category(item, room_types)
        entries.append(
            OpeningScheduleEntry(
                opening_id=str(opening.id),
                opening_type=opening.opening_type.value,
                purpose=opening.purpose.value,
                category=category,
                connected_room_ids=opening.connected_room_ids,
                wall_id=item.wall_id,
                face_ids=item.face_ids,
                width_m=width,
                height_m=height,
                sill_height_m=sill,
                area_m2=width * height,
            )
        )
        counts[(category, width, height, sill)] += 1
    entries.sort(key=lambda entry: entry.opening_id)
    groups = tuple(
        OpeningScheduleGroup(category, width, height, sill, count)
        for (category, width, height, sill), count in sorted(
            counts.items(),
            key=lambda item: (
                item[0][0].value,
                item[0][1],
                item[0][2],
                -1 if item[0][3] is None else item[0][3],
            ),
        )
    )
    return tuple(entries), groups


def _surface_for_face(geometry, face, bottom: float, top: float) -> WallFaceMeasurement:
    wall_by_id = {item.wall.id: item.wall for item in geometry.walls}
    wall = wall_by_id[face.wall_id]
    intervals = _face_intervals(face, wall.orientation)
    coverage = (
        unary_union([box(start, bottom, end, top) for start, end in intervals])
        if intervals and top > bottom
        else box(0, 0, 0, 0)
    )
    openings: list[BaseGeometry] = []
    for item in geometry.openings:
        if face.id not in item.face_ids:
            continue
        low, high = _opening_axis_interval(item.opening, wall)
        opening_bottom, opening_top = max(bottom, item.bottom), min(top, item.top)
        if opening_top <= opening_bottom:
            continue
        openings.extend(
            box(max(low, start), opening_bottom, min(high, end), opening_top)
            for start, end in intervals
            if min(high, end) > max(low, start)
        )
    deduction = (
        coverage.intersection(unary_union(openings)).area / PROJECT_UNITS_PER_METRE
        if openings
        else 0.0
    )
    length = face.geometry.length / PROJECT_UNITS_PER_METRE
    gross = length * (top - bottom)
    return WallFaceMeasurement(
        face_id=face.id,
        wall_id=face.wall_id,
        room_id=face.room_id,
        exposure=face.exposure,
        length_m=length,
        gross_area_m2=gross,
        opening_deduction_m2=deduction,
        net_area_m2=gross - deduction,
    )


def measure_wall_surfaces(
    geometry: PhysicalFloorPlanGeometry,
    *,
    exposure: str,
    bottom_height_m: float = 0.0,
    top_height_m: float | None = None,
    room_types: dict | None = None,
) -> WallSurfaceMeasurements:
    """Measure wall faces over a vertical interval, clipping openings to it."""
    top = geometry.wall_height if top_height_m is None else top_height_m
    if not isfinite(bottom_height_m) or not isfinite(
        top_height_m if top_height_m is not None else top
    ):
        raise ValueError("wall measurement heights must be finite")
    if bottom_height_m < 0 or top < bottom_height_m:
        raise ValueError("wall measurement interval must be nonnegative and ordered")
    bottom, top = min(bottom_height_m, geometry.wall_height), min(top, geometry.wall_height)
    faces = tuple(
        _surface_for_face(geometry, face, bottom, top)
        for face in geometry.wall_faces
        if face.exposure == exposure
    )
    gross = sum(face.gross_area_m2 for face in faces)
    deduction = sum(face.opening_deduction_m2 for face in faces)
    if exposure != "interior" or room_types is None:
        return WallSurfaceMeasurements(gross, deduction, gross - deduction, faces)
    by_room_raw: dict[RoomId, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for face in faces:
        if face.room_id is not None:
            by_room_raw[face.room_id][0] += face.gross_area_m2
            by_room_raw[face.room_id][1] += face.opening_deduction_m2
    by_room = tuple(
        RoomWallSurfaceMeasurement(
            room_id, room_types[room_id], values[0], values[1], values[0] - values[1]
        )
        for room_id, values in sorted(by_room_raw.items(), key=lambda item: str(item[0]))
    )
    by_type_raw: dict[RoomType, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for item in by_room:
        by_type_raw[item.room_type][0] += item.gross_area_m2
        by_type_raw[item.room_type][1] += item.opening_deduction_m2
    by_type = tuple(
        RoomTypeWallSurfaceMeasurement(room_type, values[0], values[1], values[0] - values[1])
        for room_type, values in sorted(by_type_raw.items(), key=lambda item: item[0].value)
    )
    return WallSurfaceMeasurements(gross, deduction, gross - deduction, faces, by_room, by_type)


def measure_interior_wall_lengths(
    geometry: PhysicalFloorPlanGeometry,
) -> WallLengthMeasurements:
    """Measure interior-facing wall lengths, deducting floor-level openings."""
    wall_by_id = {item.wall.id: item.wall for item in geometry.walls}
    result = []
    for face in geometry.wall_faces:
        if face.exposure != "interior":
            continue
        wall = wall_by_id[face.wall_id]
        intervals = _face_intervals(face, wall.orientation)
        openings = _merge_intervals(
            [
                _opening_axis_interval(item.opening, wall)
                for item in geometry.openings
                if face.id in item.face_ids and item.bottom == 0
            ]
        )
        deduction = (
            sum(
                max(0.0, min(end, opening_end) - max(start, opening_start))
                for start, end in intervals
                for opening_start, opening_end in openings
            )
            / PROJECT_UNITS_PER_METRE
        )
        length = sum(end - start for start, end in intervals) / PROJECT_UNITS_PER_METRE
        result.append(
            WallFaceLengthMeasurement(
                face.id, face.wall_id, face.room_id, length, deduction, length - deduction
            )
        )
    return WallLengthMeasurements(
        sum(item.eligible_length_m for item in result),
        sum(item.opening_deduction_m for item in result),
        sum(item.net_length_m for item in result),
        tuple(result),
    )


def measure_interior_wall_surfaces(
    geometry: PhysicalFloorPlanGeometry,
    *,
    bottom_height_m: float = 0.0,
    top_height_m: float | None = None,
    room_types: dict | None = None,
) -> WallSurfaceMeasurements:
    """Measure interior-facing walls over a requested vertical interval."""
    return measure_wall_surfaces(
        geometry,
        exposure="interior",
        bottom_height_m=bottom_height_m,
        top_height_m=top_height_m,
        room_types=room_types,
    )


def measure_architecture(
    floor_plan: FloorPlan,
    geometry: PhysicalFloorPlanGeometry,
    config: FloorPlanQuantitiesConfig,
) -> ArchitecturalMeasurements:
    """Calculate area, wall surface and opening schedule summaries."""
    if not isinstance(floor_plan, FloorPlan):
        raise TypeError("floor_plan must be a FloorPlan")
    if not isinstance(geometry, PhysicalFloorPlanGeometry):
        raise TypeError("geometry must be a PhysicalFloorPlanGeometry")
    if not isinstance(config, FloorPlanQuantitiesConfig):
        raise TypeError("config must be a FloorPlanQuantitiesConfig")
    if geometry.wall_height != config.wall_height:
        raise ValueError("physical geometry and measurement config use different wall heights")
    room_types = {room.id: room.room_type for room in floor_plan.rooms}
    if set(room_types) != set(geometry.room_floor_geometry):
        raise ValueError("floor plan room identities do not match physical geometry")
    if {str(opening.id) for opening in floor_plan.openings} != {
        str(item.opening.id) for item in geometry.openings
    }:
        raise ValueError("floor plan openings do not match physical geometry")
    original_shapes = [
        Polygon([(point.x, point.y) for point in room.boundary.points]) for room in floor_plan.rooms
    ]
    original = (
        unary_union(original_shapes).area / PROJECT_UNITS_PER_METRE**2 if original_shapes else 0.0
    )
    room_areas = tuple(
        RoomAreaMeasurement(
            room.id,
            room.room_type,
            geometry.room_floor_geometry[room.id].area / PROJECT_UNITS_PER_METRE**2,
        )
        for room in floor_plan.rooms
    )
    by_type_raw: dict[RoomType, float] = defaultdict(float)
    for room in room_areas:
        by_type_raw[room.room_type] += room.net_area_m2
    floor_areas = FloorAreaMeasurements(
        original_occupied_area_m2=original,
        gross_building_footprint_m2=geometry.building_footprint.area / PROJECT_UNITS_PER_METRE**2,
        floor_level_wall_footprint_m2=geometry.floor_level_wall_footprint.area
        / PROJECT_UNITS_PER_METRE**2,
        total_net_usable_area_m2=sum(room.net_area_m2 for room in room_areas),
        rooms=room_areas,
        by_room_type=tuple(
            RoomTypeAreaMeasurement(room_type, area)
            for room_type, area in sorted(by_type_raw.items(), key=lambda item: item[0].value)
        ),
    )
    interior = measure_interior_wall_surfaces(geometry, room_types=room_types)
    exterior = measure_wall_surfaces(geometry, exposure="exterior")
    tiled = measure_interior_wall_surfaces(
        geometry,
        bottom_height_m=0.0,
        top_height_m=config.bathroom_tiling_height,
        room_types=room_types,
    )
    bathroom_tile_by_room = {
        item.room_id: item.net_area_m2
        for item in tiled.by_room
        if room_types[item.room_id] in (RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM)
    }
    paintable_rooms = tuple(
        RoomPaintableWallMeasurement(
            item.room_id,
            item.room_type,
            item.net_area_m2 - bathroom_tile_by_room.get(item.room_id, 0.0),
        )
        for item in interior.by_room
    )
    paintable = PaintableWallMeasurements(
        interior_net_area_m2=sum(item.net_area_m2 for item in paintable_rooms),
        exterior_net_area_m2=exterior.net_area_m2,
        rooms=paintable_rooms,
    )
    openings, groups = _schedule(geometry, room_types)
    return ArchitecturalMeasurements(floor_areas, interior, exterior, paintable, openings, groups)
