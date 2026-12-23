"""Visualization wall footprints derived from Core's opening wall analysis."""

from fpg_core.domain import FloorPlan, RoomType
from fpg_core.floor_plan_openings import DEFAULT_OPENING_CONFIG
from fpg_core.floor_plan_openings.analysis import analyze_floor_plan
from fpg_core.floor_plan_openings.domain import WallKind, WallOrientation, WallSide
from pydantic import TypeAdapter
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

_PLAN = TypeAdapter(FloorPlan)


def _rings(shape):
    polygons = [shape] if shape.geom_type == "Polygon" else list(shape.geoms)
    return [
        {"ring": list(poly.exterior.coords)[:-1],
         "holes": [list(hole.coords)[:-1] for hole in poly.interiors]}
        for poly in polygons if poly.geom_type == "Polygon" and not poly.is_empty
    ]


def wall_payload(plan, units):
    """Return analyzed centerlines and joined wall footprints in project units."""
    # Analyze room geometry independently of saved opening metadata.
    source = _PLAN.validate_python({**plan, "openings": []})
    prepared = analyze_floor_plan(source, DEFAULT_OPENING_CONFIG)
    walls = []
    thickness = 0.15 * units
    half = thickness / 2
    for wall in prepared.walls:
        if wall.kind is WallKind.EXTERIOR:
            room_type = prepared.rooms_by_id[wall.room_ids[0]].room_type
            if room_type is RoomType.VERANDA or (
                room_type is RoomType.GARAGE and wall.exterior_side is WallSide.SOUTH
            ):
                continue
        fixed = wall.fixed_coordinate / prepared.scale
        start, end = wall.start / prepared.scale, wall.end / prepared.scale
        ring = ([[start, fixed], [end, fixed]]
                if wall.orientation is WallOrientation.HORIZONTAL
                else [[fixed, start], [fixed, end]])
        walls.append({
            "id": wall.id, "ring": ring, "kind": wall.kind.value,
            "room_ids": list(wall.room_ids), "thickness": thickness,
        })
    # Flat wall ends, with square junction patches only at connected endpoints.
    lines = [LineString(wall["ring"]) for wall in walls]
    footprints = [line.buffer(half, cap_style=2) for line in lines]
    junctions = set()
    for index, line in enumerate(lines):
        for endpoint in (line.coords[0], line.coords[-1]):
            point = Point(endpoint)
            if any(other.distance(point) < 1e-8
                   for i, other in enumerate(lines) if i != index):
                junctions.add(endpoint)
    footprints.extend(Point(point).buffer(half, cap_style=3) for point in junctions)
    joined = unary_union(footprints)
    # Use uncut walls so the slab continues beneath door and window openings.
    foundation = unary_union([joined, *(
        Polygon([(point.x, point.y) for point in room.boundary.points])
        for room in source.rooms
    )])
    # Flat caps preserve the saved opening width; the cutter spans wall thickness.
    doors, windows = [], []
    for opening in plan.get("openings", []):
        start, end = opening["start"], opening["end"]
        line = LineString([(start["x"], start["y"]), (end["x"], end["y"])])
        if line.length > 0:
            cuts = windows if opening.get("opening_type") == "window" else doors
            cuts.append(line.buffer(0.2 * units, cap_style=2))
    if doors:
        joined = joined.difference(unary_union(doors))

    # Render full-height wall portions and only the missing window sills.
    # Disjoint footprints avoid coincident horizontal faces between layers.
    upper = joined.difference(unary_union(windows)) if windows else joined
    sills = joined.difference(upper) if windows else None
    layers = [(upper, 1.0)]
    if sills is not None:
        layers.append((sills, 0.4))
    result = []
    for shape, height in layers:
        result.extend({**polygon, "height": height} for polygon in _rings(shape))
    return {"walls": walls, "wall_footprints": result,
            "foundation_footprints": _rings(foundation)}
