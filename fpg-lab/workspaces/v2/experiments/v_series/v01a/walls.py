"""Visualization wall footprints derived from Core's opening wall analysis."""

from fpg_core.domain import FloorPlan
from fpg_core.floor_plan_openings import DEFAULT_OPENING_CONFIG
from fpg_core.floor_plan_openings.analysis import analyze_floor_plan
from fpg_core.floor_plan_openings.domain import WallKind, WallOrientation
from pydantic import TypeAdapter
from shapely.geometry import LineString
from shapely.ops import unary_union

_PLAN = TypeAdapter(FloorPlan)


def wall_payload(plan, units):
    """Return analyzed centerlines and joined wall footprints in project units."""
    # Openings do not affect wall analysis; cutouts are a later rendering step.
    source = _PLAN.validate_python({**plan, "openings": []})
    prepared = analyze_floor_plan(source, DEFAULT_OPENING_CONFIG)
    walls = []
    footprints = []
    for wall in prepared.walls:
        fixed = wall.fixed_coordinate / prepared.scale
        start, end = wall.start / prepared.scale, wall.end / prepared.scale
        ring = ([[start, fixed], [end, fixed]]
                if wall.orientation is WallOrientation.HORIZONTAL
                else [[fixed, start], [fixed, end]])
        thickness = (0.2 if wall.kind is WallKind.EXTERIOR else 0.1) * units
        walls.append({
            "id": wall.id, "ring": ring, "kind": wall.kind.value,
            "room_ids": list(wall.room_ids), "thickness": thickness,
        })
        # Square caps close corners and T-junctions; union removes overlapping faces.
        footprints.append(LineString(ring).buffer(thickness / 2, cap_style=3))
    joined = unary_union(footprints)
    polygons = [joined] if joined.geom_type == "Polygon" else list(joined.geoms)
    return {
        "walls": walls,
        "wall_footprints": [
            {"ring": list(poly.exterior.coords)[:-1],
             "holes": [list(hole.coords)[:-1] for hole in poly.interiors]}
            for poly in polygons if poly.geom_type == "Polygon" and not poly.is_empty
        ],
    }
