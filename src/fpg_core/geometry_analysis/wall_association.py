from __future__ import annotations

from math import isfinite

from ..domain import (
    AnalyzedWall,
    FloorPlanOpening,
    OpeningType,
    PreparedFloorPlan,
    WallOrientation,
)


def matching_walls_for_opening(
    opening: FloorPlanOpening,
    prepared: PreparedFloorPlan,
    *,
    tolerance: float = 0.0,
) -> tuple[AnalyzedWall, ...]:
    """Return analyzed walls containing the opening centerline within tolerance."""
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative")
    scale = prepared.scale
    x1, y1 = opening.start.x, opening.start.y
    x2, y2 = opening.end.x, opening.end.y
    if abs(x2 - x1) <= tolerance and abs(y2 - y1) <= tolerance:
        return ()

    matches = []
    for wall in prepared.walls:
        fixed = wall.fixed_coordinate / scale
        start, end = wall.start / scale, wall.end / scale
        if wall.orientation is WallOrientation.HORIZONTAL:
            if (
                abs(y2 - y1) > tolerance
                or abs(y1 - fixed) > tolerance
                or abs(y2 - fixed) > tolerance
            ):
                continue
            low, high = sorted((x1, x2))
        else:
            if (
                abs(x2 - x1) > tolerance
                or abs(x1 - fixed) > tolerance
                or abs(x2 - fixed) > tolerance
            ):
                continue
            low, high = sorted((y1, y2))
        if low < start - tolerance or high > end + tolerance or high <= low:
            continue
        matches.append(wall)
    return tuple(matches)


def opening_room_ids_match_wall(opening: FloorPlanOpening, wall: AnalyzedWall) -> bool:
    """Check physical room ownership without applying opening-generation policy."""
    if opening.opening_type is OpeningType.WINDOW:
        return (
            len(opening.connected_room_ids) == 1
            and opening.connected_room_ids[0] in wall.room_ids
        )
    return (
        len(opening.connected_room_ids) == len(wall.room_ids)
        and set(opening.connected_room_ids) == set(wall.room_ids)
    )
