"""Derive centered physical walls and floor geometry from a completed plan."""

from __future__ import annotations

from math import hypot

from shapely.geometry import LineString
from shapely.geometry import Point as ShapePoint
from shapely.geometry import Polygon as ShapePolygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from ..domain import FloorPlan, OpeningPurpose, OpeningType, RoomType
from ..floor_plan_openings import DEFAULT_OPENING_CONFIG
from ..floor_plan_openings.analysis import analyze_floor_plan
from ..floor_plan_openings.features.windows import eligible_window_walls
from ..floor_plan_openings.domain import AnalyzedWall, WallKind, WallOrientation, WallSide
from .config import DEFAULT_QUANTITIES_CONFIG, FloorPlanQuantitiesConfig
from .contracts import (
    OpeningGeometry,
    PhysicalFloorPlanGeometry,
    WallFace,
    WallGeometry,
)
from .exceptions import FloorPlanQuantityError


def _room_shape(room) -> ShapePolygon:
    return ShapePolygon([(point.x, point.y) for point in room.boundary.points])


def _wall_line(wall: AnalyzedWall, scale: int) -> LineString:
    fixed, start, end = wall.fixed_coordinate / scale, wall.start / scale, wall.end / scale
    if wall.orientation is WallOrientation.HORIZONTAL:
        return LineString([(start, fixed), (end, fixed)])
    return LineString([(fixed, start), (fixed, end)])


def _is_omitted_wall(wall: AnalyzedWall, prepared) -> bool:
    if wall.kind is not WallKind.EXTERIOR:
        return False
    room_type = prepared.rooms_by_id[wall.room_ids[0]].room_type
    return room_type is RoomType.VERANDA or (
        room_type is RoomType.GARAGE and wall.exterior_side is WallSide.SOUTH
    )


def _opening_matches(opening, wall: AnalyzedWall, scale: int, prepared) -> bool:
    sx, sy = round(opening.start.x * scale), round(opening.start.y * scale)
    ex, ey = round(opening.end.x * scale), round(opening.end.y * scale)
    if wall.orientation is WallOrientation.HORIZONTAL:
        if sy != wall.fixed_coordinate or ey != wall.fixed_coordinate:
            return False
        low, high = sorted((sx, ex))
    else:
        if sx != wall.fixed_coordinate or ex != wall.fixed_coordinate:
            return False
        low, high = sorted((sy, ey))
    if not wall.start <= low < high <= wall.end:
        return False
    if opening.opening_type is OpeningType.WINDOW:
        if not opening.connected_room_ids:
            return False
        return wall in eligible_window_walls(
            prepared, DEFAULT_OPENING_CONFIG, opening.connected_room_ids[0]
        )
    return set(opening.connected_room_ids) == set(wall.room_ids)


def _face_geometry(
    joined: BaseGeometry, wall: AnalyzedWall, scale: int, offset: float
) -> BaseGeometry:
    fixed, start, end = wall.fixed_coordinate / scale, wall.start / scale, wall.end / scale
    if wall.orientation is WallOrientation.HORIZONTAL:
        candidate = LineString(
            [(start - abs(offset), fixed + offset), (end + abs(offset), fixed + offset)]
        )
    else:
        candidate = LineString(
            [(fixed + offset, start - abs(offset)), (fixed + offset, end + abs(offset))]
        )
    return joined.boundary.intersection(candidate)


def derive_physical_geometry(
    floor_plan: FloorPlan,
    config: FloorPlanQuantitiesConfig = DEFAULT_QUANTITIES_CONFIG,
) -> PhysicalFloorPlanGeometry:
    """Derive physical geometry without modifying the supplied completed plan.

    Horizontal dimensions use project units at the established 10 units/metre
    scale; vertical opening extents are returned in metres.
    """
    if not isinstance(floor_plan, FloorPlan):
        raise TypeError("floor_plan must be a FloorPlan")
    if not isinstance(config, FloorPlanQuantitiesConfig):
        raise TypeError("config must be a FloorPlanQuantitiesConfig")
    prepared = analyze_floor_plan(floor_plan, DEFAULT_OPENING_CONFIG)
    rooms = {room.id: _room_shape(room) for room in floor_plan.rooms}
    walls = tuple(wall for wall in prepared.walls if not _is_omitted_wall(wall, prepared))
    half = config.wall_thickness / 2
    lines = [_wall_line(wall, prepared.scale) for wall in walls]
    wall_shapes = [line.buffer(half, cap_style="flat", join_style="mitre") for line in lines]
    junctions = {
        endpoint
        for index, line in enumerate(lines)
        for endpoint in (line.coords[0], line.coords[-1])
        if any(
            other.distance(ShapePoint(endpoint)) < 1e-8
            for i, other in enumerate(lines)
            if i != index
        )
    }
    wall_shapes.extend(ShapePoint(point).buffer(half, cap_style="square") for point in junctions)
    joined = unary_union(wall_shapes) if wall_shapes else ShapePolygon()

    wall_faces: list[WallFace] = []
    opening_faces: dict[str, tuple[str, ...]] = {}
    interior_faces_claimed = {}
    exterior_faces_claimed = []
    for wall_index, wall in enumerate(walls):
        room_ids = wall.room_ids
        face_ids = []
        for room_id in room_ids:
            room = rooms[room_id]
            fixed, start, end = (
                wall.fixed_coordinate / prepared.scale,
                wall.start / prepared.scale,
                wall.end / prepared.scale,
            )
            middle = (start + end) / 2
            epsilon = 1e-5
            if wall.orientation is WallOrientation.HORIZONTAL:
                inside_positive = room.contains(ShapePoint(middle, fixed + epsilon))
                inside_negative = room.contains(ShapePoint(middle, fixed - epsilon))
            else:
                inside_positive = room.contains(ShapePoint(fixed + epsilon, middle))
                inside_negative = room.contains(ShapePoint(fixed - epsilon, middle))
            if inside_positive == inside_negative:
                raise FloorPlanQuantityError(
                    f"could not determine room-facing side for wall {wall.id}"
                )
            offset = half if inside_positive else -half
            face_id = f"{wall.id}:room:{room_id}"
            interior_geometry = _face_geometry(joined, wall, prepared.scale, offset)
            if room_id in interior_faces_claimed:
                interior_geometry = interior_geometry.difference(
                    unary_union(interior_faces_claimed[room_id])
                )
            interior_faces_claimed.setdefault(room_id, []).append(interior_geometry)
            wall_faces.append(
                WallFace(
                    face_id,
                    wall.id,
                    room_id,
                    "interior",
                    interior_geometry,
                )
            )
            face_ids.append(face_id)
            if wall.kind is WallKind.EXTERIOR:
                outside_id = f"{wall.id}:exterior"
                exterior_geometry = _face_geometry(
                    joined, wall, prepared.scale, -offset
                )
                endpoint_caps = []
                centerline = lines[wall_index]
                for endpoint in (centerline.coords[0], centerline.coords[-1]):
                    if any(
                        index != wall_index and other.distance(ShapePoint(endpoint)) < 1e-8
                        for index, other in enumerate(lines)
                    ):
                        continue
                    x, y = endpoint
                    end_line = (
                        LineString([(x, fixed - half), (x, fixed + half)])
                        if wall.orientation is WallOrientation.HORIZONTAL
                        else LineString([(fixed - half, y), (fixed + half, y)])
                    )
                    endpoint_caps.append(joined.boundary.intersection(end_line))
                if endpoint_caps:
                    exterior_geometry = exterior_geometry.union(unary_union(endpoint_caps))
                if exterior_faces_claimed:
                    exterior_geometry = exterior_geometry.difference(
                        unary_union(exterior_faces_claimed)
                    )
                exterior_faces_claimed.append(exterior_geometry)
                wall_faces.append(
                    WallFace(
                        outside_id,
                        wall.id,
                        None,
                        "exterior",
                        exterior_geometry,
                    )
                )
                face_ids.append(outside_id)
        opening_faces[wall.id] = tuple(face_ids)

    opening_geometry: list[OpeningGeometry] = []
    floor_cuts = []
    thresholds = {}
    matched_wall_by_opening = {}
    wall_shape_by_id = {
        wall.id: shape for wall, shape in zip(walls, wall_shapes[: len(walls)], strict=True)
    }
    for opening in floor_plan.openings:
        matches = [
            wall
            for wall in prepared.walls
            if _opening_matches(opening, wall, prepared.scale, prepared)
        ]
        if len(matches) != 1:
            state = "unmatched" if not matches else "ambiguous"
            raise FloorPlanQuantityError(f"opening {opening.id} is {state} against analyzed walls")
        wall = matches[0]
        if wall not in walls:
            raise FloorPlanQuantityError(f"opening {opening.id} is on an excluded exterior wall")
        bathroom_window = opening.opening_type is OpeningType.WINDOW and any(
            prepared.rooms_by_id[room_id].room_type
            in (RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM)
            for room_id in opening.connected_room_ids
        )
        if opening.opening_type is OpeningType.WINDOW:
            bottom = (
                config.bathroom_window_sill_height if bathroom_window else config.window_sill_height
            )
            height = config.bathroom_window_height if bathroom_window else config.window_height
        else:
            bottom = 0.0
            height = (
                config.cased_opening_height
                if opening.purpose is OpeningPurpose.CASED_OPENING
                else config.door_height
            )
            line_length = hypot(opening.end.x - opening.start.x, opening.end.y - opening.start.y)
            if line_length <= 0:
                raise FloorPlanQuantityError(f"opening {opening.id} has zero width")
            cut = (
                LineString([(opening.start.x, opening.start.y), (opening.end.x, opening.end.y)])
                .buffer(half, cap_style="flat")
                .intersection(wall_shape_by_id[wall.id])
            )
            floor_cuts.append(cut)
            thresholds[opening.id] = cut
        width = hypot(opening.end.x - opening.start.x, opening.end.y - opening.start.y)
        opening_geometry.append(
            OpeningGeometry(
                opening, wall.id, opening_faces[wall.id], width, bottom, bottom + height
            )
        )
        matched_wall_by_opening[opening.id] = wall

    floor_wall_shape = joined.difference(unary_union(floor_cuts)) if floor_cuts else joined
    floor_rooms = {}
    for room_id, shape in rooms.items():
        room_geometry = shape.difference(floor_wall_shape)
        for item in opening_geometry:
            if item.opening.opening_type is OpeningType.WINDOW:
                continue
            wall = matched_wall_by_opening[item.opening.id]
            threshold = thresholds[item.opening.id]
            if wall.kind is WallKind.SHARED:
                if room_id in item.opening.connected_room_ids:
                    threshold = threshold.intersection(shape)
                else:
                    continue
            elif room_id != wall.room_ids[0]:
                continue
            room_geometry = room_geometry.union(threshold)
        floor_rooms[room_id] = room_geometry
    occupied = unary_union([*rooms.values(), joined]) if rooms else joined
    return PhysicalFloorPlanGeometry(
        walls=tuple(
            WallGeometry(wall, shape)
            for wall, shape in zip(walls, wall_shapes[: len(walls)], strict=True)
        ),
        wall_faces=tuple(wall_faces),
        openings=tuple(opening_geometry),
        wall_footprint=joined,
        floor_level_wall_footprint=floor_wall_shape,
        room_floor_geometry=floor_rooms,
        building_footprint=occupied,
        wall_height=config.wall_height,
    )
