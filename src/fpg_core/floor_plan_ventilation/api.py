"""Prepare a deterministic airflow network from a finalized floor plan."""

from __future__ import annotations

from math import ceil, hypot
from time import perf_counter

from shapely.geometry import LineString
from shapely.geometry import Polygon as ShapePolygon
from shapely.ops import unary_union

from ..domain import (
    ExecutionMetadata,
    FeatureExecution,
    FloorPlan,
    OpeningType,
    Point,
    Polygon,
    RoomId,
    RoomType,
    WallKind,
    WallSide,
)
from ..geometry_analysis import (
    WallAnalysisConfig,
    WallAnalysisError,
    analyze_wall_topology,
    matching_walls_for_opening,
    opening_room_ids_match_wall,
)
from .config import (
    OpeningCategory,
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    WindDirection,
    classify_opening,
)
from .contracts import (
    AirflowConnection,
    AirflowNode,
    AnalysisStatus,
    HallwaySection,
    NaturalVentilationAnalysis,
    NodeKind,
    PreparationDiagnostic,
    PreparedAirflowNetwork,
)
from .exceptions import (
    VentilationConfigurationError,
    VentilationExecutionError,
    VentilationInputError,
    VentilationPreparationError,
)

__all__ = [
    "AnalysisStatus",
    "NaturalVentilationAnalysis",
    "PhysicalMetricsConfig",
    "PressureSolverConfig",
    "PreparedAirflowNetwork",
    "VentilationConfig",
    "VentilationConfigurationError",
    "VentilationExecutionError",
    "VentilationInputError",
    "VentilationPreparationError",
    "analyze_natural_ventilation",  # noqa: F822
    "analyze_prepared_airflow_network",  # noqa: F822
    "prepare_airflow_network",
]


def __getattr__(name: str):
    if name in {"analyze_natural_ventilation", "analyze_prepared_airflow_network"}:
        from . import analysis

        return getattr(analysis, name)
    raise AttributeError(name)
def _shape(polygon: Polygon) -> ShapePolygon:
    return ShapePolygon([(point.x, point.y) for point in polygon.points])


def _polygon(shape: ShapePolygon, scale: int) -> Polygon:
    return Polygon(tuple(Point(x, y) for x, y in list(shape.exterior.coords)[:-1]))


def _hallway_sections(
    room_id: RoomId,
    boundary: Polygon,
    scale: int,
    max_length_m: float | None,
) -> tuple[HallwaySection, ...]:
    shape = _shape(boundary)
    min_x, min_y, max_x, max_y = shape.bounds
    rectangle = ShapePolygon(((min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)))
    if shape.equals(rectangle):
        length = max(max_x - min_x, max_y - min_y)
        count = 1 if max_length_m is None else max(1, ceil(length / (max_length_m * scale)))
        result = []
        for index in range(count):
            if max_x - min_x >= max_y - min_y:
                x1 = min_x + (max_x - min_x) * index / count
                x2 = min_x + (max_x - min_x) * (index + 1) / count
                part = ShapePolygon(((x1, min_y), (x2, min_y), (x2, max_y), (x1, max_y)))
            else:
                y1 = min_y + (max_y - min_y) * index / count
                y2 = min_y + (max_y - min_y) * (index + 1) / count
                part = ShapePolygon(((min_x, y1), (max_x, y1), (max_x, y2), (min_x, y2)))
            result.append(HallwaySection(
                room_id, index, _polygon(part, scale), part.area / scale**2,
                Point(part.centroid.x, part.centroid.y),
            ))
        return tuple(result)

    # Partition only at existing boundary coordinates; no extra cuts are introduced.
    xs = sorted({point.x for point in boundary.points})
    ys = sorted({point.y for point in boundary.points})
    rows: list[tuple[float, float, float, float]] = []
    for y1, y2 in zip(ys, ys[1:], strict=False):
        runs: list[tuple[float, float]] = []
        for x1, x2 in zip(xs, xs[1:], strict=False):
            cell = ShapePolygon(((x1, y1), (x2, y1), (x2, y2), (x1, y2)))
            if shape.covers(cell):
                if runs and abs(runs[-1][1] - x1) < 1e-9:
                    runs[-1] = (runs[-1][0], x2)
                else:
                    runs.append((x1, x2))
        rows.extend((x1, y1, x2, y2) for x1, x2 in runs)

    merged: list[tuple[float, float, float, float]] = []
    for x1, y1, x2, y2 in rows:
        prior = next((i for i, (a, b, c, d) in enumerate(merged)
                      if abs(a - x1) < 1e-9 and abs(c - x2) < 1e-9 and abs(d - y1) < 1e-9), None)
        if prior is None:
            merged.append((x1, y1, x2, y2))
        else:
            a, b, c, _ = merged[prior]
            merged[prior] = (a, b, c, y2)
    sections: list[HallwaySection] = []
    covered = []
    for bounds in merged:
        x1, y1, x2, y2 = bounds
        part = ShapePolygon(((x1, y1), (x2, y1), (x2, y2), (x1, y2)))
        covered.append(part)
        length = max(x2 - x1, y2 - y1)
        count = 1 if max_length_m is None else max(1, ceil(length / (max_length_m * scale)))
        for index in range(count):
            if x2 - x1 >= y2 - y1:
                left = x1 + (x2 - x1) * index / count
                right = x1 + (x2 - x1) * (index + 1) / count
                section_shape = ShapePolygon(((left, y1), (right, y1), (right, y2), (left, y2)))
            else:
                front = y1 + (y2 - y1) * index / count
                back = y1 + (y2 - y1) * (index + 1) / count
                section_shape = ShapePolygon(((x1, front), (x2, front), (x2, back), (x1, back)))
            sections.append(HallwaySection(
                room_id, len(sections), _polygon(section_shape, scale),
                section_shape.area / scale**2,
                Point(section_shape.centroid.x, section_shape.centroid.y),
            ))
    if not sections or abs(unary_union(covered).symmetric_difference(shape).area) > 1e-7:
        raise VentilationPreparationError(f"hallway {room_id} could not be partitioned without gaps")
    return tuple(sections)


def _side_direction(side: WallSide | None) -> WindDirection | None:
    if side is None:
        return None
    return {
        WallSide.SOUTH: WindDirection.FRONT,
        WallSide.NORTH: WindDirection.BACK,
        WallSide.WEST: WindDirection.LEFT,
        WallSide.EAST: WindDirection.RIGHT,
    }.get(side)


def _section_axis(section: HallwaySection) -> str:
    shape = _shape(section.geometry)
    min_x, min_y, max_x, max_y = shape.bounds
    return "horizontal" if max_x - min_x >= max_y - min_y else "vertical"


def prepare_airflow_network(
    floor_plan: FloorPlan,
    config: VentilationConfig,
    wall_analysis_config: WallAnalysisConfig,
    *,
    include_details: bool = False,
) -> FeatureExecution[PreparedAirflowNetwork, None]:
    """Prepare nodes and opening connections without calculating air pressure."""
    if not isinstance(floor_plan, FloorPlan):
        raise VentilationInputError("floor_plan must be a FloorPlan")
    if not isinstance(config, VentilationConfig):
        raise VentilationConfigurationError("config must be a VentilationConfig")
    if not isinstance(wall_analysis_config, WallAnalysisConfig):
        raise VentilationConfigurationError("wall_analysis_config must be a WallAnalysisConfig")
    if not isinstance(include_details, bool):
        raise VentilationInputError("include_details must be a boolean")
    started_at = perf_counter()
    try:
        prepared = analyze_wall_topology(floor_plan, wall_analysis_config)
    except WallAnalysisError as exc:
        raise VentilationPreparationError(f"floor plan wall analysis failed: {exc}") from exc
    except Exception as exc:
        raise VentilationExecutionError(
            f"unexpected wall analysis failure during ventilation preparation: {exc}"
        ) from exc

    room_by_id = {room.id: room for room in floor_plan.rooms}
    if len(room_by_id) != len(floor_plan.rooms):
        raise VentilationPreparationError("floor plan contains duplicate room identities")
    scale = config.project_units_per_meter
    wall_scale = prepared.scale
    nodes: list[AirflowNode] = []
    connections: list[AirflowConnection] = []
    diagnostics: list[PreparationDiagnostic] = []
    hallway_sections: dict[RoomId, tuple[HallwaySection, ...]] = {}
    room_node_ids: dict[RoomId, tuple[str, ...]] = {}

    for room in floor_plan.rooms:
        shape = _shape(room.boundary)
        area_m2 = shape.area / scale**2
        if area_m2 <= 0:
            raise VentilationPreparationError(f"room {room.id} has no floor area")
        if room.room_type is RoomType.VERANDA:
            exposure = tuple(wall.exterior_side for wall in prepared.walls
                             if wall.kind is WallKind.EXTERIOR and room.id in wall.room_ids
                             and wall.exterior_side is not None)
            exposure_directions = tuple(sorted(
                {direction for direction in map(_side_direction, exposure) if direction is not None},
                key=lambda direction: direction.value,
            ))
            node_id = f"exterior:veranda:{room.id}"
            nodes.append(AirflowNode(node_id, NodeKind.EXTERIOR, room.id, room.room_type,
                                     room.boundary, None, None,
                                     exposure_directions=exposure_directions))
            room_node_ids[room.id] = (node_id,)
            if not exposure:
                diagnostics.append(PreparationDiagnostic(
                    "veranda_exposure_unavailable", "Veranda has no analyzed exterior edge.", room_id=room.id
                ))
            continue
        if room.room_type is RoomType.HALLWAY:
            sections = _hallway_sections(
                room.id,
                room.boundary,
                scale,
                config.max_straight_hallway_section_length_m,
            )
            hallway_sections[room.id] = sections
            ids = []
            for section in sections:
                node_id = f"room:{room.id}:section:{section.index}"
                ids.append(node_id)
                nodes.append(AirflowNode(node_id, NodeKind.HALLWAY_SECTION, room.id,
                    room.room_type, section.geometry,
                    section.area_m2 * config.ceiling_height_m,
                    section.area_m2, section.index))
            room_node_ids[room.id] = tuple(ids)
        else:
            node_id = f"room:{room.id}"
            nodes.append(AirflowNode(node_id, NodeKind.ROOM, room.id, room.room_type,
                                     room.boundary, area_m2 * config.ceiling_height_m,
                                     area_m2))
            room_node_ids[room.id] = (node_id,)

    # Adjacency is the shared geometric edge between disjoint hallway sections.
    for room_id, sections in hallway_sections.items():
        adjacent = []
        for i, first in enumerate(sections):
            first_shape = _shape(first.geometry)
            for second in sections[i + 1:]:
                shared = first_shape.boundary.intersection(_shape(second.geometry).boundary)
                width = shared.length / scale
                if width <= 0:
                    continue
                start, end = shared.coords[0], shared.coords[-1]
                adjacent.append((first, second, width, start, end))
        degree: dict[int, int] = {section.index: 0 for section in sections}
        for first, second, _, _, _ in adjacent:
            degree[first.index] += 1
            degree[second.index] += 1
        for first, second, width, start, end in adjacent:
            point_a, point_b = Point(*start), Point(*end)
            node_a = f"room:{room_id}:section:{first.index}"
            node_b = f"room:{room_id}:section:{second.index}"
            passage_length = hypot(
                second.centroid.x - first.centroid.x,
                second.centroid.y - first.centroid.y,
            )
            for section in (first, second):
                if degree[section.index] == 1:
                    section_shape = _shape(section.geometry)
                    min_x, min_y, max_x, max_y = section_shape.bounds
                    passage_length += max(max_x - min_x, max_y - min_y) / 2
            connections.append(AirflowConnection(
                f"passage:{room_id}:{first.index}:{second.index}", node_a, node_b,
                OpeningCategory.VIRTUAL_HALLWAY_PASSAGE, None, width,
                config.ceiling_height_m, width * config.ceiling_height_m, 1.0,
                width * config.ceiling_height_m, None,
                config.passage_resistance.coefficient,
                int(_section_axis(first) != _section_axis(second)), None,
                (point_a, point_b), True, False,
                passage_length / scale,
            ))

    opening_ids = [opening.id for opening in floor_plan.openings]
    if len(set(opening_ids)) != len(opening_ids):
        raise VentilationPreparationError("floor plan contains duplicate opening identities")
    for opening in floor_plan.openings:
        line = LineString(((opening.start.x, opening.start.y), (opening.end.x, opening.end.y)))
        matches = matching_walls_for_opening(opening, prepared, tolerance=1e-7)
        if len(matches) != 1:
            raise VentilationPreparationError(
                f"opening {opening.id} is {'unmatched' if not matches else 'ambiguous'} against analyzed walls"
            )
        wall = matches[0]
        if any(room_id not in room_by_id for room_id in opening.connected_room_ids):
            raise VentilationPreparationError(f"opening {opening.id} references an unknown room")
        if not opening_room_ids_match_wall(opening, wall):
            raise VentilationPreparationError(
                f"opening {opening.id} room association disagrees with its wall"
            )
        # Windows store one owner, while the analyzed wall gives both physical endpoints.
        endpoint_room_ids = (
            wall.room_ids
            if opening.opening_type is OpeningType.WINDOW
            else opening.connected_room_ids
        )
        room_types = tuple(room_by_id[room_id].room_type for room_id in opening.connected_room_ids)
        category = classify_opening(opening.opening_type, opening.purpose, room_types)
        width_m = hypot(opening.end.x - opening.start.x, opening.end.y - opening.start.y) / scale
        if width_m <= 0:
            raise VentilationPreparationError(f"opening {opening.id} has zero width")
        height = config.opening_height(category)
        availability = config.availability_factor(category)
        area = width_m * height
        endpoints = []
        for room_id in endpoint_room_ids:
            if room_by_id[room_id].room_type is RoomType.VERANDA:
                endpoints.append(room_node_ids[room_id][0])
            elif room_by_id[room_id].room_type is RoomType.HALLWAY:
                sections = hallway_sections[room_id]
                overlaps = [
                    (line.intersection(_shape(section.geometry).buffer(1e-7)).length, section.index)
                    for section in sections
                ]
                overlap, section_index = max(overlaps, key=lambda item: (item[0], -item[1]))
                if overlap <= 1e-7:
                    raise VentilationPreparationError(f"opening {opening.id} cannot be assigned to a hallway section")
                endpoints.append(f"room:{room_id}:section:{section_index}")
            else:
                endpoints.append(room_node_ids[room_id][0])
        if len(endpoints) == 1:
            side = wall.exterior_side
            if side is None:
                raise VentilationPreparationError(f"opening {opening.id} has no exterior orientation")
            external_id = f"exterior:{side.value}:{opening.id}"
            nodes.append(AirflowNode(external_id, NodeKind.EXTERIOR, None, None, None, None, None))
            endpoints.append(external_id)
        if len(endpoints) != 2:
            raise VentilationPreparationError(f"opening {opening.id} must connect two network endpoints")
        direction = _side_direction(wall.exterior_side) if wall.kind is WallKind.EXTERIOR else None
        connections.append(AirflowConnection(
            f"opening:{opening.id}", endpoints[0], endpoints[1], category, str(opening.id),
            width_m, height, area, availability, area * availability,
            config.discharge_coefficient(category), None, 0, direction,
            (opening.start, opening.end),
        ))

    garage_rooms = [room for room in floor_plan.rooms if room.room_type is RoomType.GARAGE]
    for garage in garage_rooms:
        front_walls = [wall for wall in prepared.walls if wall.kind is WallKind.EXTERIOR
                       and garage.id in wall.room_ids and wall.exterior_side is WallSide.SOUTH]
        if not front_walls:
            diagnostics.append(PreparationDiagnostic(
                "garage_front_boundary_missing", "Garage has no analyzed front-side exterior wall.", room_id=garage.id
            ))
            continue
        wall = min(front_walls, key=lambda item: (item.fixed_coordinate, item.start, item.id))
        width_m = wall.length / wall_scale / scale
        y = wall.fixed_coordinate / wall_scale
        start_x, end_x = wall.start / wall_scale, wall.end / wall_scale
        geometry = (Point(start_x, y), Point(end_x, y))
        external_id = f"exterior:garage:{garage.id}:front"
        nodes.append(AirflowNode(external_id, NodeKind.EXTERIOR, None, None, None, None, None))
        area = width_m * config.open_garage_entrance_height_m
        connections.append(AirflowConnection(
            f"synthetic:garage-entrance:{garage.id}", room_node_ids[garage.id][0], external_id,
            OpeningCategory.OPEN_GARAGE_ENTRANCE, None, width_m,
            config.open_garage_entrance_height_m, area, 1.0, area,
            config.discharge_coefficient(OpeningCategory.OPEN_GARAGE_ENTRANCE), None,
            0, WindDirection.FRONT, geometry, False, True,
        ))

    return FeatureExecution(
        result=PreparedAirflowNetwork(tuple(nodes), tuple(connections), tuple(diagnostics), scale, config),
        details=None,
        metadata=ExecutionMetadata(include_details, perf_counter() - started_at),
    )
