"""Serialize Core quantity geometry for V-01-A's existing Three.js viewer."""

from math import ceil, floor

from shapely.geometry import LineString, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from fpg_core.domain import OpeningPurpose, OpeningType, RoomType
from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE
from infrastructure.visualization.floor_plan import floor_plan_payload

from .labels import label_regions


_GENERAL_FLOOR_TYPES = frozenset({
    RoomType.LIVING_ROOM,
    RoomType.DINING_ROOM,
    RoomType.BEDROOM,
    RoomType.KITCHEN,
    RoomType.HALLWAY,
})
_BATHROOM_TYPES = frozenset({RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM})
_SKIRTING_DISPLAY_HEIGHT_M = 0.06


def _polygons(geometry: BaseGeometry):
    if geometry.is_empty:
        return
    if geometry.geom_type == "Polygon":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from _polygons(part)


def _rings(geometry: BaseGeometry):
    return [
        {
            "ring": [[float(x), float(y)] for x, y in list(polygon.exterior.coords)[:-1]],
            "holes": [
                [[float(x), float(y)] for x, y in list(interior.coords)[:-1]]
                for interior in polygon.interiors
            ],
        }
        for polygon in _polygons(geometry)
    ]


def _line_parts(geometry: BaseGeometry):
    if geometry.geom_type == "LineString":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from _line_parts(part)


def _opening_cut(wall, opening):
    bounds = wall.footprint.bounds
    start, end = opening.opening.start, opening.opening.end
    if wall.wall.orientation.value == "horizontal":
        low, high = sorted((start.x, end.x))
        strip = box(low, bounds[1] - 1, high, bounds[3] + 1)
    else:
        low, high = sorted((start.y, end.y))
        strip = box(bounds[0] - 1, low, bounds[2] + 1, high)
    return wall.footprint.intersection(strip)


def quantity_payload(record, case, result):
    """Build viewer data from a completed quantity result, preserving identities."""
    stage = next(
        stage for stage in reversed(case.get("stages") or [])
        if stage.get("name") == OPENING_STAGE
    )
    document = export_stage(record, case, stage)
    plan = document["floor_plan"]
    units = float(document["project_units_per_meter"])
    metadata = floor_plan_payload(
        plan, document, case.get("name") or "Case", "Core physical geometry"
    )
    geometry = result.physical_geometry
    room_metadata = {str(room["id"]): room for room in metadata.get("rooms", [])}
    floor_geometry = {str(room_id): shape for room_id, shape in geometry.room_floor_geometry.items()}
    room_areas = {
        str(room.room_id): room.net_area_m2
        for room in result.measurements.floor_areas.rooms
    }

    rooms = []
    for room in plan.get("rooms", []):
        room_id = str(room["id"])
        shape = floor_geometry.get(room_id)
        source = room_metadata.get(room_id, {})
        if shape is None:
            continue
        parts = sorted(_polygons(shape), key=lambda part: part.area, reverse=True)
        net_area = room_areas[room_id]
        for index, part in enumerate(parts):
            ring = [[float(x), float(y)] for x, y in list(part.exterior.coords)[:-1]]
            holes = [
                [[float(x), float(y)] for x, y in list(interior.coords)[:-1]]
                for interior in part.interiors
            ]
            room_payload = {
                "id": room_id,
                "label": source.get("label", room.get("name") or room_id),
                "color": source.get("color", "#b0b0b0"),
                "ring": ring,
                "holes": holes,
            }
            if index == 0:
                layout = label_regions(ring, units, holes=holes)
                room_payload["label_layout"] = {"area": net_area, "regions": layout["regions"]}
            rooms.append(room_payload)

    cuts = []
    opening_cuts = []
    wall_by_id = {wall.wall.id: wall for wall in geometry.walls}
    for opening in geometry.openings:
        wall = wall_by_id.get(opening.wall_id)
        if wall is None:
            raise ValueError(f"Opening {opening.opening.id} has no physical wall geometry")
        cut = _opening_cut(wall, opening)
        if cut.is_empty:
            raise ValueError(f"Opening {opening.opening.id} has no physical cut geometry")
        cuts.append(cut)
        opening_cuts.append((opening, cut))

    wall_footprints = []

    def add_wall_geometry(shape, bottom, top, **metadata_values):
        wall_footprints.extend(
            {
                **polygon,
                "bottom": float(bottom),
                "height": float(top - bottom),
                **metadata_values,
            }
            for polygon in _rings(shape)
            if top > bottom
        )

    solid = geometry.wall_footprint.difference(unary_union(cuts)) if cuts else geometry.wall_footprint
    add_wall_geometry(solid, 0, geometry.wall_height, wall_ids=[item.wall.id for item in geometry.walls])
    for opening, cut in opening_cuts:
        if opening.bottom > 0:
            add_wall_geometry(
                cut, 0, opening.bottom, wall_id=opening.wall_id,
                opening_id=str(opening.opening.id), infill="sill",
            )
        if opening.top < geometry.wall_height:
            add_wall_geometry(
                cut, opening.top, geometry.wall_height, wall_id=opening.wall_id,
                opening_id=str(opening.opening.id), infill="head",
            )

    opening_metadata = {
        item["id"]: item for item in metadata.get("openings", [])
    }
    openings = []
    for item in geometry.openings:
        opening = item.opening
        source = opening_metadata.get(str(opening.id), {})
        openings.append({
            "id": str(opening.id),
            "opening_type": opening.opening_type.value,
            "purpose": opening.purpose.value,
            "category": source.get("category", opening.opening_type.value),
            "ring": [[opening.start.x, opening.start.y], [opening.end.x, opening.end.y]],
            "start": [opening.start.x, opening.start.y],
            "end": [opening.end.x, opening.end.y],
            "width": item.width,
            "bottom": item.bottom,
            "top": item.top,
            "wall_id": item.wall_id,
            "face_ids": list(item.face_ids),
        })

    wall_faces = [
        {
            "id": face.id,
            "wall_id": face.wall_id,
            "room_id": None if face.room_id is None else str(face.room_id),
            "exposure": face.exposure,
            "lines": [
                [[float(x), float(y)] for x, y in line.coords]
                for line in _line_parts(face.geometry)
            ],
        }
        for face in geometry.wall_faces
    ]
    physical_wall_footprint = _rings(geometry.wall_footprint)
    floor_level_wall_footprint = _rings(geometry.floor_level_wall_footprint)
    building_footprint = _rings(geometry.building_footprint)
    return {
        "case": metadata.get("case"),
        "message": "Core physical geometry",
        "units": units,
        "rooms": rooms,
        "walls": [
            {
                "id": wall.wall.id,
                "kind": wall.wall.kind.value,
                "room_ids": [str(room_id) for room_id in wall.wall.room_ids],
            }
            for wall in geometry.walls
        ],
        "physical_wall_footprint": physical_wall_footprint,
        "floor_level_wall_footprint": floor_level_wall_footprint,
        "building_footprint": building_footprint,
        "wall_footprints": wall_footprints,
        "foundation_footprints": building_footprint,
        "openings": openings,
        "wall_faces": wall_faces,
        "physical_wall_height": geometry.wall_height,
    }


def _segments(geometry):
    for line in _line_parts(geometry):
        coordinates = list(line.coords)
        for first, second in zip(coordinates, coordinates[1:]):
            if first != second:
                yield (float(first[0]), float(first[1])), (float(second[0]), float(second[1]))


def _line_pieces(geometry):
    for line in _line_parts(geometry):
        coordinates = list(line.coords)
        for first, second in zip(coordinates, coordinates[1:]):
            if first != second:
                yield [(float(first[0]), float(first[1])), (float(second[0]), float(second[1]))]


def _opening_interval(opening, wall):
    if wall.wall.orientation.value == "horizontal":
        return sorted((opening.opening.start.x, opening.opening.end.x))
    return sorted((opening.opening.start.y, opening.opening.end.y))


def _surface_quads(geometry, face_ids, vertical_range, openings, *, cut_openings=True):
    wall_by_id = {wall.wall.id: wall for wall in geometry.walls}
    opening_by_face = {}
    for opening in openings:
        for face_id in opening.face_ids:
            opening_by_face.setdefault(face_id, []).append(opening)

    quads = []
    for face in geometry.wall_faces:
        if face.id not in face_ids:
            continue
        bottom, top = vertical_range(face)
        if top <= bottom:
            continue
        wall = wall_by_id[face.wall_id]
        wall_axis = 0 if wall.wall.orientation.value == "horizontal" else 1
        face_openings = opening_by_face.get(face.id, ()) if cut_openings else ()
        opening_intervals = [
            (*_opening_interval(opening, wall), opening.bottom, opening.top)
            for opening in face_openings
        ]
        for first, second in _segments(face.geometry):
            dx, dy = second[0] - first[0], second[1] - first[1]
            axis = 0 if abs(dx) >= abs(dy) else 1
            start, end = first[axis], second[axis]
            low, high = sorted((start, end))
            if high <= low:
                continue
            aligned = axis == wall_axis
            boundaries = {low, high}
            if aligned:
                for open_low, open_high, open_bottom, open_top in opening_intervals:
                    if min(high, open_high) > max(low, open_low) and min(top, open_top) > max(bottom, open_bottom):
                        boundaries.add(max(low, open_low))
                        boundaries.add(min(high, open_high))
            ordered = sorted(boundaries)
            for first_axis, second_axis in zip(ordered, ordered[1:]):
                if second_axis <= first_axis:
                    continue
                middle = (first_axis + second_axis) / 2
                blocked = [
                    (max(bottom, open_bottom), min(top, open_top))
                    for open_low, open_high, open_bottom, open_top in opening_intervals
                    if aligned and open_low <= middle <= open_high
                    and min(top, open_top) > max(bottom, open_bottom)
                ]
                visible = []
                for cut_low, cut_high in sorted(blocked):
                    if not visible or cut_low > visible[-1][1]:
                        visible.append([cut_low, cut_high])
                    else:
                        visible[-1][1] = max(visible[-1][1], cut_high)
                heights = []
                cursor = bottom
                for cut_low, cut_high in visible:
                    if cut_low > cursor:
                        heights.append((cursor, cut_low))
                    cursor = max(cursor, cut_high)
                if cursor < top:
                    heights.append((cursor, top))
                for z_bottom, z_top in heights:
                    first_fraction = (first_axis - start) / (end - start)
                    second_fraction = (second_axis - start) / (end - start)
                    point_a = [first[0] + dx * first_fraction, first[1] + dy * first_fraction]
                    point_b = [first[0] + dx * second_fraction, first[1] + dy * second_fraction]
                    quads.append({
                        "points": [point_a, point_b],
                        "bottom": z_bottom,
                        "top": z_top,
                        "face_id": face.id,
                        "wall_id": face.wall_id,
                    })
    return quads


def _grid_segments(shape, width, length):
    if shape.is_empty:
        return []
    min_x, min_y, max_x, max_y = shape.bounds
    result = []
    for x_index in range(ceil(min_x / width), floor(max_x / width) + 1):
        x = x_index * width
        result.extend(_line_pieces(shape.intersection(LineString([(x, min_y - 1), (x, max_y + 1)]))))
    for y_index in range(ceil(min_y / length), floor(max_y / length) + 1):
        y = y_index * length
        result.extend(_line_pieces(shape.intersection(LineString([(min_x - 1, y), (max_x + 1, y)]))))
    seen = set()
    unique = []
    for line in result:
        rounded = tuple(tuple(round(value, 6) for value in point) for point in line)
        identity = min(rounded, tuple(reversed(rounded)))
        if identity not in seen:
            seen.add(identity)
            unique.append(line)
    return unique


def quantity_overlay_payload(result, config, mode, *, show_grid=False):
    """Adapt Core floor and face geometry into display-only coverage surfaces."""
    geometry = result.physical_geometry
    room_types = {str(room.room_id): room.room_type for room in result.measurements.floor_areas.rooms}
    floor_groups = []
    grid_segments = []
    wall_surfaces = []

    if mode == "floor_tiles":
        groups = (
            ("general", _GENERAL_FLOOR_TYPES, config.general_floor_tiles),
            ("bathroom", _BATHROOM_TYPES, config.bathroom_floor_tiles),
        )
        for group, eligible_types, dimensions in groups:
            shapes = [
                shape for room_id, shape in geometry.room_floor_geometry.items()
                if room_types.get(str(room_id)) in eligible_types and not shape.is_empty
            ]
            combined = unary_union(shapes) if shapes else None
            polygons = _rings(combined) if combined is not None else []
            floor_groups.append({"group": group, "polygons": polygons})
            if show_grid and combined is not None:
                grid_segments.extend(_grid_segments(combined, dimensions.width, dimensions.length))

    elif mode == "bathroom_wall_tiles":
        face_ids = {face.face_id for face in result.materials.bathroom_wall_tiles.faces}
        wall_surfaces = _surface_quads(
            geometry, face_ids,
            lambda _face: (0.0, min(config.bathroom_tiling_height, geometry.wall_height)),
            geometry.openings,
        )
    elif mode == "interior_paintable":
        face_ids = {face.id for face in geometry.wall_faces if face.exposure == "interior"}
        wall_surfaces = _surface_quads(
            geometry, face_ids,
            lambda face: (
                min(config.bathroom_tiling_height, geometry.wall_height)
                if face.room_id is not None and room_types.get(str(face.room_id)) in _BATHROOM_TYPES
                else 0.0,
                geometry.wall_height,
            ),
            geometry.openings,
        )
    elif mode == "exterior_paintable":
        face_ids = {face.id for face in geometry.wall_faces if face.exposure == "exterior"}
        wall_surfaces = _surface_quads(
            geometry, face_ids, lambda _face: (0.0, geometry.wall_height), geometry.openings
        )
    elif mode == "skirting":
        face_ids = {
            face.id for face in geometry.wall_faces
            if face.exposure == "interior" and face.room_id is not None
            and room_types.get(str(face.room_id)) in _GENERAL_FLOOR_TYPES
        }
        non_window_openings = tuple(
            opening for opening in geometry.openings
            if opening.opening.opening_type is not OpeningType.WINDOW
            or opening.opening.purpose is OpeningPurpose.CASED_OPENING
        )
        wall_surfaces = _surface_quads(
            geometry, face_ids,
            lambda _face: (0.0, min(_SKIRTING_DISPLAY_HEIGHT_M, geometry.wall_height)),
            non_window_openings,
        )

    return {
        "mode": mode,
        "floor_groups": floor_groups,
        "grid_segments": grid_segments,
        "wall_surfaces": wall_surfaces,
    }
