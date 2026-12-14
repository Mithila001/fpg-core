from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry

from .recesses import lines, polygons


@dataclass(frozen=True)
class ExteriorWallSegment:
    start: float
    end: float
    position: float
    geometry: LineString

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class ExteriorWallStep:
    location: float
    depth: float
    geometry: LineString
    before: ExteriorWallSegment
    after: ExteriorWallSegment


@dataclass(frozen=True)
class ExteriorProfile:
    direction: str
    segments: tuple[ExteriorWallSegment, ...]
    steps: tuple[ExteriorWallStep, ...]


def exterior_profile(footprint: BaseGeometry, direction: str) -> ExteriorProfile:
    """Measure the outward silhouette of a rectilinear occupied footprint."""
    return _exterior_profiles(footprint, (direction,))[direction]


def _exterior_profiles(
    footprint: BaseGeometry, directions: tuple[str, ...]
) -> dict[str, ExteriorProfile]:
    """Internal batched measurement: one probe per interval and axis.

    Keep segment merging and boundary coverage independent for each direction.
    The public single-direction operation uses the same implementation.
    """
    for direction in directions:
        if direction not in ("front", "back", "left", "right"):
            raise ValueError(f"unknown exterior direction: {direction}")
    parts = polygons(footprint)
    if not parts:
        return {direction: ExteriorProfile(direction, (), ()) for direction in directions}
    left, bottom, right, top = footprint.bounds
    result: dict[str, ExteriorProfile] = {}
    for horizontal, axis_directions in (
        (True, ("front", "back")), (False, ("left", "right"))
    ):
        requested = tuple(d for d in axis_directions if d in directions)
        if not requested:
            continue
        coords = sorted(
            {
                (x if horizontal else y)
                for polygon in parts
                for ring in (polygon.exterior, *polygon.interiors)
                for x, y in ring.coords
            }
        )
        by_direction: dict[str, list[ExteriorWallSegment]] = {
            d: [] for d in requested
        }
        for start, end in zip(coords, coords[1:], strict=False):
            mid = (start + end) / 2
            probe = (
                LineString(((mid, bottom), (mid, top)))
                if horizontal
                else LineString(((left, mid), (right, mid)))
            )
            intersections = lines(footprint.intersection(probe))
            if not intersections:
                continue
            values = [
                value
                for part in intersections
                for x, y in part.coords
                for value in ((y if horizontal else x),)
            ]
            for direction in requested:
                low_side = direction in ("front", "left")
                position = min(values) if low_side else max(values)
                segments = by_direction[direction]
                segment_start = start
                if segments and segments[-1].end == start and segments[-1].position == position:
                    segment_start = segments.pop().start
                geometry = (
                    LineString(((segment_start, position), (end, position)))
                    if horizontal
                    else LineString(((position, segment_start), (position, end)))
                )
                segments.append(ExteriorWallSegment(segment_start, end, position, geometry))

        for direction, segments in by_direction.items():
            steps = []
            for before, after in zip(segments, segments[1:], strict=False):
                if before.end != after.start or before.position == after.position:
                    continue
                location = before.end
                geometry = (
                    LineString(((location, before.position), (location, after.position)))
                    if horizontal
                    else LineString(((before.position, location), (after.position, location)))
                )
                if not footprint.boundary.covers(geometry):
                    continue
                steps.append(
                    ExteriorWallStep(
                        location, abs(after.position - before.position), geometry, before, after
                    )
                )
            result[direction] = ExteriorProfile(direction, tuple(segments), tuple(steps))
    return {direction: result[direction] for direction in directions}
