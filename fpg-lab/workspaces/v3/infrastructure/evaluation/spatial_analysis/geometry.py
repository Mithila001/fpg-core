"""Shared geometry operations."""

from itertools import combinations

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union


def _shape(polygon):
    return Polygon([(float(point.x), float(point.y)) for point in polygon.vertices])


def _contained_rectangles(region, width, height, *, work_limit=150_000):
    """Enumerate contained vertex-aligned rectangles within a fixed work budget."""
    xs = sorted({x for x, _ in region.exterior.coords[:-1]})
    ys = sorted({y for _, y in region.exterior.coords[:-1]})
    count = len(xs) * (len(xs) - 1) * len(ys) * (len(ys) - 1) // 4
    if count > work_limit:
        return None
    return (rect for x0, x1 in combinations(xs, 2) if x1 - x0 + 1e-9 >= width
            for y0, y1 in combinations(ys, 2) if y1 - y0 + 1e-9 >= height
            if region.covers(rect := box(x0, y0, x1, y1)))


def _grid_rectangle(region, width, height=None, *, work_limit=150_000):
    rectangles = _contained_rectangles(region, width, width if height is None else height, work_limit=work_limit)
    if rectangles is None:
        return None, False
    witness = next(rectangles, None)
    return (witness.bounds if witness is not None else None), True


def qualifying_rectangle(region, width, height, *, allow_rotation=False):
    """Find one qualifying contained rectangle, reporting bounded-search uncertainty."""
    orientations = ((width, height), (height, width)) if allow_rotation and width != height else ((width, height),)
    witnesses = []
    for x_size, y_size in orientations:
        witness, complete = _grid_rectangle(region, x_size, y_size)
        if not complete:
            return None, False
        if witness is not None:
            witnesses.append(witness)
    return (witnesses[0] if witnesses else None), True


def _room_shapes(candidate):
    return {room.id: _shape(room.polygon) for room in candidate.rooms}


def _segments(poly):
    coords = list(poly.exterior.coords)
    return [LineString([coords[i], coords[i + 1]]) for i in range(len(coords) - 1)]


def _external_spans(room_id, shapes):
    own = shapes[room_id]
    shared = [own.boundary.intersection(other.boundary) for key, other in shapes.items() if key != room_id]
    result = own.boundary
    if shared:
        result = result.difference(unary_union(shared))
    return result


def _linear_length(geometry):
    if geometry.is_empty:
        return 0.0
    if geometry.geom_type == "LineString":
        return geometry.length
    if geometry.geom_type == "MultiLineString" or geometry.geom_type == "GeometryCollection":
        return sum(_linear_length(part) for part in geometry.geoms)
    return 0.0


def _recess_result(footprint, policy):
    from .recesses import analyze_recesses

    return analyze_recesses(footprint, policy)
