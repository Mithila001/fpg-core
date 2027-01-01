"""Lazy shared geometry measurements for completed rooms."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

from shapely.geometry import LineString, box
from shapely.ops import unary_union


_WORK_LIMIT = 150_000


@dataclass(frozen=True, slots=True)
class UsableRegions:
    complete: bool
    rectangles: tuple[object, ...]
    union: object | None
    largest: object | None
    coverage: float | None
    residual: object | None


@dataclass(slots=True)
class RoomGeometry:
    room_id: str
    shape: object
    area: float
    perimeter: float
    bounds: tuple[float, float, float, float]
    wall_segments: tuple[object, ...]
    _usable: dict[tuple[float, float, bool], UsableRegions] = field(default_factory=dict)

    def usable_measurements(self):
        return tuple({"minimum_width": width, "minimum_length": length,
                      "rotation_allowed": rotate, "complete": result.complete,
                      "qualifying_region_exists": bool(result.rectangles),
                      "qualifying_rectangle_count": len(result.rectangles),
                      "largest_bounds": tuple(map(float, result.largest.bounds)) if result.largest else None,
                      "largest_dimensions": (float(result.largest.bounds[2] - result.largest.bounds[0]),
                                             float(result.largest.bounds[3] - result.largest.bounds[1])) if result.largest else None,
                      "coverage": result.coverage,
                      "residual_area": float(result.residual.area) if result.residual is not None else None,
                      "residual_regions": tuple({"area": float(part.area), "bounds": tuple(map(float, part.bounds))}
                                                for part in ((result.residual.geoms if result.residual.geom_type == "MultiPolygon" else (result.residual,))
                                                             if result.residual is not None and not result.residual.is_empty else ()))}
                     for (width, length, rotate), result in sorted(self._usable.items()))

    def usable_regions(self, width: float, length: float, *, allow_rotation=False) -> UsableRegions:
        key = (float(width), float(length), bool(allow_rotation and width != length))
        if key in self._usable:
            return self._usable[key]
        orientations = ((width, length), (length, width)) if allow_rotation and width != length else ((width, length),)
        points = self.shape.exterior.coords[:-1]
        xs, ys = sorted({point[0] for point in points}), sorted({point[1] for point in points})
        work = sum((len(xs) * (len(xs) - 1) // 2) * (len(ys) * (len(ys) - 1) // 2) for _ in orientations)
        if work > _WORK_LIMIT:
            result = UsableRegions(False, (), None, None, None, None)
        else:
            rectangles = tuple(
                rectangle
                for min_x, max_x in combinations(xs, 2)
                for min_y, max_y in combinations(ys, 2)
                if any(max_x - min_x + 1e-9 >= w and max_y - min_y + 1e-9 >= h for w, h in orientations)
                if self.shape.covers(rectangle := box(min_x, min_y, max_x, max_y))
            )
            usable = unary_union(rectangles) if rectangles else None
            result = UsableRegions(True, rectangles, usable,
                                   max(rectangles, key=lambda item: item.area) if rectangles else None,
                                   min(1.0, usable.area / self.area) if usable is not None and self.area else 0.0,
                                   self.shape.difference(usable) if usable is not None else self.shape)
        self._usable[key] = result
        return result


def residual_extensions(shape, core):
    """Measure rectangular wings with one straight connection; flag complex regions."""
    residual = shape.difference(core)
    parts = tuple(residual.geoms) if residual.geom_type == "MultiPolygon" else (() if residual.is_empty else (residual,))
    records = []
    for part in parts:
        if part.geom_type != "Polygon" or part.area <= 1e-8:
            continue
        x0, y0, x1, y1 = part.bounds
        connection = part.boundary.intersection(core.boundary)
        width = float(connection.length)
        reliable = part.equals(box(x0, y0, x1, y1)) and connection.geom_type == "LineString" and width > 1e-8
        records.append({"area": float(part.area), "breadth": min(x1-x0, y1-y0),
                        "connection_width": width, "depth": float(part.area) / width if width else None,
                        "depth_to_connection": float(part.area) / width**2 if width else None,
                        "complete": reliable})
    return tuple(records)


def _normalized_walls(shape, tolerance=1e-8):
    lines = []
    for first, second in zip(shape.exterior.coords, list(shape.exterior.coords)[1:]):
        candidate = LineString((first, second))
        if lines:
            previous = lines[-1]
            a, b = previous.coords[0], previous.coords[-1]
            cross = (b[0] - a[0]) * (second[1] - first[1]) - (b[1] - a[1]) * (second[0] - first[0])
            if abs(cross) <= tolerance and previous.distance(candidate) <= tolerance:
                lines[-1] = LineString((a, second))
                continue
        lines.append(candidate)
    if len(lines) > 1 and lines[-1].distance(lines[0]) <= tolerance:
        a, b = lines[-1].coords[0], lines[-1].coords[-1]
        c, d = lines[0].coords[0], lines[0].coords[-1]
        cross = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
        if abs(cross) <= tolerance:
            lines[0] = LineString((a, d))
            lines.pop()
    return tuple(lines)


def analyze_rooms(shapes) -> dict[str, RoomGeometry]:
    """Create per-evaluation room measurements; qualifying rectangles stay lazy."""
    return {room_id: RoomGeometry(room_id, shape, float(shape.area), float(shape.length),
                                  tuple(map(float, shape.bounds)), _normalized_walls(shape))
            for room_id, shape in shapes.items()}
