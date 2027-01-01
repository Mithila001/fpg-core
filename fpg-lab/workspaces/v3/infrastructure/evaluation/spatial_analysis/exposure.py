"""Shared exterior-boundary, direction and placement measurements."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

_DIRECTIONS = {"south": (0, -1), "north": (0, 1), "west": (-1, 0), "east": (1, 0)}
_OPPOSITE = {"south": "north", "north": "south", "west": "east", "east": "west"}


@dataclass(frozen=True, slots=True)
class RoomExposure:
    exterior_boundary: object
    total_length: float
    longest_span: float
    directional: tuple[tuple[str, float], ...]
    directional_longest: tuple[tuple[str, float], ...]
    front_setback: float
    rear_setback: float
    rear_area_fraction: float
    site_front_setback: float | None


def _lines(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return (geometry,)
    return tuple(line for part in getattr(geometry, "geoms", ()) for line in _lines(part))


def _longest(lines):
    intervals = {"x": {}, "y": {}}
    for line in lines:
        for a, b in zip(line.coords, list(line.coords)[1:]):
            if abs(a[1] - b[1]) <= 1e-7:
                intervals["x"].setdefault(round(a[1], 7), []).append(tuple(sorted((a[0], b[0]))))
            elif abs(a[0] - b[0]) <= 1e-7:
                intervals["y"].setdefault(round(a[0], 7), []).append(tuple(sorted((a[1], b[1]))))
    longest = 0.0
    for groups in intervals.values():
        for spans in groups.values():
            start = None
            end = None
            for low, high in sorted(spans):
                if end is not None and low <= end + 1e-7:
                    end = max(end, high)
                else:
                    if end is not None:
                        longest = max(longest, end - start)
                    start, end = low, high
            if end is not None:
                longest = max(longest, end - start)
    return longest


def _projections(geometry, direction):
    dx, dy = direction
    x0, y0, x1, y1 = geometry.bounds
    values = (x0 * dx + y0 * dy, x0 * dx + y1 * dy, x1 * dx + y0 * dy, x1 * dx + y1 * dy)
    return min(values), max(values)


def analyze_exposure(shapes, footprint, front: str, buildable=None):
    """Measure exterior room spans and footprint-relative placement once per candidate."""
    room_ids = sorted(shapes)
    shared = {room_id: [] for room_id in room_ids}
    for index, left in enumerate(room_ids):
        for right in room_ids[index + 1:]:
            overlap = shapes[left].boundary.intersection(shapes[right].boundary)
            if not overlap.is_empty:
                shared[left].append(overlap)
                shared[right].append(overlap)
    fwd = _DIRECTIONS[front]
    back = _DIRECTIONS[_OPPOSITE[front]]
    fp_front = _projections(footprint, fwd)[1]
    fp_rear = _projections(footprint, back)[1]
    pad = max(footprint.bounds[2] - footprint.bounds[0], footprint.bounds[3] - footprint.bounds[1], 1.0) + 1
    minx, miny, maxx, maxy = footprint.bounds
    if fwd[0]:
        middle = (minx + maxx) / 2
        front_half = box(minx - pad, miny - pad, middle, maxy + pad) if fwd[0] < 0 else box(middle, miny - pad, maxx + pad, maxy + pad)
    else:
        middle = (miny + maxy) / 2
        front_half = box(minx - pad, miny - pad, maxx + pad, middle) if fwd[1] < 0 else box(minx - pad, middle, maxx + pad, maxy + pad)
    build_front = _projections(buildable, fwd)[1] if buildable is not None and not buildable.is_empty else None
    output = {}
    for room_id, shape in shapes.items():
        boundary = shape.boundary.difference(unary_union(shared[room_id])) if shared[room_id] else shape.boundary
        lines = _lines(boundary)
        directional = {name: 0.0 for name in _DIRECTIONS}
        directional_lines = {name: [] for name in _DIRECTIONS}
        for line in lines:
            points = list(line.coords)
            for a, b in zip(points, points[1:]):
                segment = LineString((a, b))
                if segment.length <= 1e-8:
                    continue
                midpoint = segment.interpolate(0.5, normalized=True)
                candidates = (("south", (0, -1), (0, 1)), ("north", (0, 1), (0, -1)),
                              ("west", (-1, 0), (1, 0)), ("east", (1, 0), (-1, 0)))
                for name, outside_direction, inside_direction in candidates:
                    outside = Point(midpoint.x + outside_direction[0] * 1e-5, midpoint.y + outside_direction[1] * 1e-5)
                    inside = Point(midpoint.x + inside_direction[0] * 1e-5, midpoint.y + inside_direction[1] * 1e-5)
                    if not footprint.covers(outside) and footprint.covers(inside):
                        directional[name] += segment.length
                        directional_lines[name].append(segment)
                        break
        room_front, room_rear = _projections(shape, fwd)[1], _projections(shape, back)[1]
        area_fraction = shape.intersection(front_half).area / shape.area if shape.area else 0.0
        output[room_id] = RoomExposure(boundary, float(boundary.length), _longest(lines),
                                       tuple(sorted(directional.items())),
                                       tuple((name, _longest(spans)) for name, spans in sorted(directional_lines.items())),
                                       max(0.0, fp_front - room_front),
                                       max(0.0, fp_rear - room_rear), float(1 - area_fraction),
                                       max(0.0, build_front - room_front) if build_front is not None else None)
    return output
