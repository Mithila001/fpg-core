"""Visualization wall footprints derived from Core's opening wall analysis."""

from math import sqrt

from fpg_core.domain import FloorPlan, WallOrientation
from fpg_core.floor_plan_quantities import FloorPlanQuantitiesConfig, derive_physical_geometry
from fpg_core.geometry_analysis import WallAnalysisConfig
from pydantic import TypeAdapter
from shapely.geometry import LineString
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
    thickness = 0.15 * units
    physical = derive_physical_geometry(
        source,
        FloorPlanQuantitiesConfig(wall_thickness=thickness),
        WallAnalysisConfig(coordinate_scale=units),
    )
    walls = []
    scale = physical.coordinate_scale
    for item in physical.walls:
        wall = item.wall
        fixed = wall.fixed_coordinate / scale
        start, end = wall.start / scale, wall.end / scale
        ring = ([[start, fixed], [end, fixed]]
                if wall.orientation is WallOrientation.HORIZONTAL
                else [[fixed, start], [fixed, end]])
        walls.append({
            "id": wall.id, "ring": ring, "kind": wall.kind.value,
            "room_ids": list(wall.room_ids), "thickness": thickness,
        })
    joined = physical.wall_footprint
    foundation = physical.building_footprint
    # Partition the solid into full-height walls and opening-specific infill.
    # All elevations are metres; horizontal coordinates remain project units.
    openings = []
    for opening in plan.get("openings", []):
        start, end = opening["start"], opening["end"]
        line = LineString([(start["x"], start["y"]), (end["x"], end["y"])])
        if line.length > 0:
            openings.append((opening, line, line.buffer(0.2 * units, cap_style=2)))
    solid = joined.difference(unary_union([cut for _, _, cut in openings])) if openings else joined
    result = []

    def add(shape, bottom, top, outline=True):
        result.extend({**polygon, "bottom": bottom, "height": top - bottom,
                       "outline": outline} for polygon in _rings(shape))

    add(solid, 0, 2.8)
    remaining = joined.difference(solid)
    for opening, line, cut in openings:
        infill = remaining.intersection(cut)
        remaining = remaining.difference(cut)
        if opening.get("opening_type") == "window":
            add(infill, 0, 0.9)
        elif opening.get("purpose") == "cased_opening":
            radius = min(line.length / (2 * units), 2.1)
            spring = 2.1 - radius
            # Thin horizontal bands approximate the semicircle without 3D booleans.
            for i in range(32):
                low = spring + radius * i / 32
                high = spring + radius * (i + 1) / 32
                fraction = (i + 0.5) / 32
                half_width = radius * units * sqrt(1 - fraction ** 2)
                middle = line.length / 2
                narrow = LineString([
                    line.interpolate(max(0, middle - half_width)),
                    line.interpolate(min(line.length, middle + half_width)),
                ]).buffer(0.2 * units, cap_style=2)
                add(infill.difference(narrow), low, high, outline=False)
        add(infill, 2.1, 2.8)
    return {
        "walls": walls,
        "wall_footprints": result,
        "foundation_footprints": _rings(foundation),
    }
