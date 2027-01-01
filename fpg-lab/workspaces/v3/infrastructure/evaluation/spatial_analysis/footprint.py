"""Authoritative measurements of occupied room geometry."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, sqrt

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union


@dataclass(frozen=True, slots=True)
class FootprintAnalysis:
    occupied: object
    occupied_area: float
    perimeter: float
    components: tuple[object, ...]
    shared_boundaries: tuple[tuple[str, str, float], ...]
    shared_boundary_geometry: tuple[tuple[str, str, tuple[tuple[tuple[float, float], ...], ...]], ...]
    exterior_boundary: object
    enclosed_boundaries: tuple[object, ...]
    perimeter_segments: tuple[tuple[tuple[float, float], tuple[float, float], float], ...]
    enclosed_void_area: float
    bounds: tuple[float, float, float, float] | None
    frontmost: float | None
    rearmost: float | None
    turn_count: int
    compactness: float | None


def _turns(ring):
    points = list(ring.coords)[:-1]
    return sum(
        1 for index, point in enumerate(points)
        if abs((point[0] - points[index - 1][0]) * (points[(index + 1) % len(points)][1] - point[1])
               - (point[1] - points[index - 1][1]) * (points[(index + 1) % len(points)][0] - point[0])) > 1e-8
    )


def analyze_footprint(room_shapes, front: str) -> FootprintAnalysis:
    """Measure the actual occupied union and preserve room-boundary semantics."""
    occupied = unary_union(tuple(room_shapes.values())) if room_shapes else Polygon()
    components = tuple(occupied.geoms) if occupied.geom_type == "MultiPolygon" else (() if occupied.is_empty else (occupied,))
    shared = []
    shared_geometry = []
    room_ids = sorted(room_shapes)
    for index, first in enumerate(room_ids):
        for second in room_ids[index + 1:]:
            overlap = room_shapes[first].boundary.intersection(room_shapes[second].boundary)
            length = float(overlap.length)
            if length > 1e-8:
                shared.append((first, second, length))
                segments = tuple(tuple((float(x), float(y)) for x, y in line.coords)
                                 for line in _lines(overlap))
                shared_geometry.append((first, second, segments))
    void_area = sum(Polygon(ring).area for part in components for ring in part.interiors)
    exterior_boundary = unary_union(tuple(LineString(part.exterior.coords) for part in components)) if components else LineString()
    enclosed_boundaries = tuple(LineString(ring.coords) for part in components for ring in part.interiors)
    perimeter_segments = tuple((tuple(map(float, left)), tuple(map(float, right)),
                                hypot(right[0] - left[0], right[1] - left[1]))
                               for part in components
                               for left, right in zip(part.exterior.coords, list(part.exterior.coords)[1:]))
    if occupied.is_empty:
        bounds = None
        frontmost = rearmost = None
        turns = 0
        compactness = None
    else:
        bounds = tuple(map(float, occupied.bounds))
        min_x, min_y, max_x, max_y = bounds
        axis_min, axis_max = (min_y, max_y) if front in {"south", "north"} else (min_x, max_x)
        frontmost, rearmost = (axis_min, axis_max) if front in {"south", "west"} else (axis_max, axis_min)
        turns = sum(_turns(part.exterior) for part in components)
        compactness = 4 * 3.141592653589793 * occupied.area / (occupied.length ** 2) if occupied.length else None
    return FootprintAnalysis(occupied, float(occupied.area), float(occupied.length), components,
                             tuple(shared), tuple(shared_geometry), exterior_boundary, enclosed_boundaries,
                             perimeter_segments,
                             float(void_area), bounds, frontmost, rearmost,
                             turns, compactness)


def _lines(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return (geometry,)
    return tuple(line for part in getattr(geometry, "geoms", ()) for line in _lines(part))
