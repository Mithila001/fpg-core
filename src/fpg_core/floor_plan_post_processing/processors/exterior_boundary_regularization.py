from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from ...domain import RoomRole, RoomType, RoomWidthAxis
from ...geometry_analysis import (
    exterior_profiles,
    is_rectilinear,
    lines,
    occupied_footprint,
    shared_boundary,
)
from ..config import ExteriorBoundaryRegularizationConfig
from ..contracts import (
    FloorPlanProcessor,
    ProcessorOutcome,
    ProcessorStatus,
    RepairDiagnostic,
)
from ..geometry import from_shapely, to_shapely


@dataclass(frozen=True)
class _Wall:
    room_id: object
    start: float
    end: float
    position: float


def _exposed_walls(direction, shapes, tolerance):
    footprint = occupied_footprint(shapes.values())
    result = []
    horizontal = direction in ("front", "back")
    for segment in exterior_profiles(footprint, (direction,))[direction].segments:
        cuts = {segment.start, segment.end}
        for shape in shapes.values():
            for line in lines(shape.boundary.intersection(segment.geometry)):
                cuts.update((line.coords[0][0 if horizontal else 1],
                             line.coords[-1][0 if horizontal else 1]))
        ordered = sorted(cuts)
        for start, end in zip(ordered, ordered[1:], strict=False):
            if end - start <= tolerance:
                continue
            span = (LineString(((start, segment.position), (end, segment.position))) if horizontal
                    else LineString(((segment.position, start), (segment.position, end))))
            owners = [room_id for room_id, shape in shapes.items()
                      if shape.boundary.intersection(span).length >= end - start - tolerance]
            if len(owners) == 1:
                result.append(_Wall(owners[0], start, end, segment.position))
    return result


def _original_position(shape, direction, midpoint, tolerance):
    horizontal = direction in ("front", "back")
    positions = []
    points = list(shape.exterior.coords)
    for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
        if horizontal and abs(y1 - y2) <= tolerance and min(x1, x2) - tolerance <= midpoint <= max(x1, x2) + tolerance:
            positions.append(y1)
        elif not horizontal and abs(x1 - x2) <= tolerance and min(y1, y2) - tolerance <= midpoint <= max(y1, y2) + tolerance:
            positions.append(x1)
    if not positions:
        return None
    return min(positions) if direction in ("front", "left") else max(positions)


def _move(shape, wall, direction, target):
    horizontal = direction in ("front", "back")
    patch = (box(wall.start, min(wall.position, target), wall.end, max(wall.position, target))
             if horizontal else box(min(wall.position, target), wall.start,
                                   max(wall.position, target), wall.end))
    outward = target < wall.position if direction in ("front", "left") else target > wall.position
    candidate = unary_union((shape, patch)) if outward else shape.difference(patch)
    return candidate.simplify(0)


def _minimums(room, shape, spec, tolerance):
    if spec is None or spec.room_type is not room.room_type:
        return "room specification is unavailable"
    x0, y0, x1, y1 = shape.bounds
    width, height = x1 - x0, y1 - y0
    measured = {RoomWidthAxis.X: width, RoomWidthAxis.Y: height,
                RoomWidthAxis.ANY: min(width, height)}[spec.size.width_axis]
    if measured + tolerance < spec.size.min_width or shape.area + tolerance < spec.size.min_area:
        return "functional minimum room size"
    return None


class ExteriorBoundaryRegularizationProcessor(FloorPlanProcessor):
    processor_id = "exterior_boundary_regularization"
    description = "Align nearby directional exterior wall segments within room allowances."
    config_type = ExteriorBoundaryRegularizationConfig

    def is_applicable(self, floor_plan, context, config):
        if context.specification is None:
            return False, "room specification is unavailable"
        if not any(room.role is RoomRole.STANDARD for room in floor_plan.rooms):
            return False, "no standard rooms exist"
        if any(not is_rectilinear(tuple((point.x, point.y) for point in room.boundary.points),
                                  context.numeric.tolerance)
               for room in floor_plan.rooms if room.role is RoomRole.STANDARD):
            return False, "regularization requires rectilinear rooms"
        return True, "applicable"

    def process(self, floor_plan, context, config):
        tolerance = context.numeric.tolerance
        rooms = {room.id: room for room in floor_plan.rooms if room.role is RoomRole.STANDARD}
        shapes = {room_id: to_shapely(room.boundary) for room_id, room in rooms.items()}
        originals = dict(shapes)
        floor_shape = to_shapely(floor_plan.boundary).buffer(tolerance)
        footprint = occupied_footprint(shapes.values())
        left, front, right, rear = footprint.bounds
        limits = {"left": left, "front": front, "right": right, "back": rear}
        specs = {item.id: item for item in context.specification.rooms}
        directions = ("front", "back", "left", "right")
        eligible = accepted = 0
        affected = set()
        diagnostics = []
        rejected = {}

        def reject(reason, group, direction):
            rejected[reason] = rejected.get(reason, 0) + 1
            if context.include_details:
                diagnostics.append(RepairDiagnostic(
                    "rejected", detail=reason,
                    associated_room_ids=tuple(dict.fromkeys(wall.room_id for wall in group)),
                    metrics={"direction": direction}))

        initial_count = sum(len(_exposed_walls(d, shapes, tolerance)) for d in directions)
        seen = set()

        for _ in range(max(1, initial_count * 2)):
            changed = False
            signature = tuple((d, tuple((w.room_id, w.start, w.end, w.position)
                                       for w in _exposed_walls(d, shapes, tolerance)))
                              for d in directions)
            if signature in seen:
                break
            seen.add(signature)
            for direction in directions:
                walls = _exposed_walls(direction, shapes, tolerance)
                threshold = config.maximum_front_offset if direction == "front" else config.maximum_other_offset
                low_side = direction in ("front", "left")
                for start in range(len(walls)):
                    chosen = None
                    for end in range(len(walls), start + 1, -1):
                        group = walls[start:end]
                        if len(group) < 2 or any(
                            a.end != b.start for a, b in zip(group, group[1:], strict=False)
                        ):
                            continue
                        positions = [wall.position for wall in group]
                        if max(positions) - min(positions) > threshold + tolerance:
                            continue
                        eligible += 1
                        intervals = []
                        for wall in group:
                            midpoint = (wall.start + wall.end) / 2
                            original = _original_position(originals[wall.room_id], direction, midpoint, tolerance)
                            if original is None:
                                reject("original wall correspondence unavailable", group, direction)
                                intervals = []
                                break
                            room = rooms[wall.room_id]
                            if room.room_type is RoomType.HALLWAY:
                                shrink, expand = config.hallway_max_shrinkage, config.hallway_max_expansion
                            elif room.room_type is RoomType.VERANDA:
                                shrink, expand = config.veranda_max_shrinkage, config.veranda_max_expansion
                            else:
                                shrink, expand = config.general_max_shrinkage, config.general_max_expansion
                            low, high = ((original - expand, original + shrink) if low_side
                                         else (original - shrink, original + expand))
                            if low_side:
                                low = max(low, limits[direction])
                            else:
                                high = min(high, limits[direction])
                            intervals.append((low, high, original))
                        if not intervals:
                            continue
                        low = max(item[0] for item in intervals)
                        high = min(item[1] for item in intervals)
                        if low > high + tolerance:
                            reject("no common room movement allowance", group, direction)
                            continue
                        grid = context.numeric.grid_size
                        first, last = ceil((low - tolerance) / grid), floor((high + tolerance) / grid)
                        if first > last:
                            reject("no grid-aligned common target", group, direction)
                            continue
                        if max(positions) - min(positions) <= tolerance:
                            continue
                        targets = sorted((index * grid for index in range(first, last + 1)), key=lambda value: (
                            sum(abs(value - wall.position) for wall in group),
                            sum(max(0.0, value - wall.position if low_side else wall.position - value)
                                for wall in group), abs(value - sum(positions) / len(positions)), value))
                        for target in targets:
                            if all(abs(target - wall.position) <= tolerance for wall in group):
                                continue
                            trial = dict(shapes)
                            group_room_ids = tuple(dict.fromkeys(wall.room_id for wall in group))
                            for wall in group:
                                trial[wall.room_id] = _move(trial[wall.room_id], wall, direction, target)
                            reason = None
                            for room_id in group_room_ids:
                                candidate = trial[room_id]
                                if (not isinstance(candidate, Polygon) or candidate.is_empty
                                        or not candidate.is_valid or candidate.interiors
                                        or not is_rectilinear(tuple(candidate.exterior.coords)[:-1], tolerance)):
                                    reason = "invalid room polygon"
                                    break
                                if not floor_shape.covers(candidate):
                                    reason = "outside floor boundary"
                                    break
                                minx, miny, maxx, maxy = candidate.bounds
                                if minx < left - tolerance or miny < front - tolerance or maxx > right + tolerance or maxy > rear + tolerance:
                                    reason = "outside original footprint extents"
                                    break
                                reason = _minimums(rooms[room_id], candidate, specs.get(room_id), tolerance)
                                if reason:
                                    break
                                for other_id, other in trial.items():
                                    if other_id != room_id and candidate.intersection(other).area > tolerance:
                                        reason = "room overlap"
                                        break
                                    if (other_id != room_id
                                        and shared_boundary(originals[room_id], originals[other_id]).length > tolerance
                                        and shared_boundary(candidate, other).length <= tolerance):
                                        reason = "shared-wall contact removed"
                                        break
                                if reason:
                                    break
                            if reason:
                                rejected[reason] = rejected.get(reason, 0) + 1
                                if context.include_details:
                                    diagnostics.append(RepairDiagnostic("rejected", detail=reason,
                                        associated_room_ids=tuple(w.room_id for w in group),
                                        metrics={"direction": direction, "target": target}))
                                continue
                            for room_id in group_room_ids:
                                if trial[room_id].symmetric_difference(shapes[room_id]).area > tolerance:
                                    shapes[room_id] = trial[room_id]
                                    affected.add(room_id)
                            diagnostics.append(RepairDiagnostic("accepted", detail=direction,
                                associated_room_ids=tuple(dict.fromkeys(wall.room_id for wall in group)),
                                metrics={"direction": direction, "target": target,
                                         "rooms_aligned": len(group_room_ids)}))
                            for wall in group:
                                movement = target - wall.position
                                diagnostics.append(RepairDiagnostic(
                                    "movement", room_id=wall.room_id, detail=direction,
                                    bounds=(wall.start, wall.position, wall.end, target),
                                    metrics={"direction": direction, "expansion": max(0, -movement if low_side else movement),
                                             "shrinkage": max(0, movement if low_side else -movement)}))
                            accepted += 1
                            changed = True
                            chosen = end
                            break
                        if chosen is not None:
                            break
                    if chosen is not None:
                        break
                if changed:
                    break
            if not changed:
                break

        for room_id in affected:
            rooms[room_id].boundary = from_shapely(shapes[room_id], tolerance)
        return ProcessorOutcome(
            ProcessorStatus.CHANGED if affected else ProcessorStatus.NO_CHANGE,
            "exterior boundary regularization complete",
            tuple(sorted(affected, key=str)),
            metrics={"eligible_alignment_groups": eligible, "accepted_corrections": accepted,
                     "rejected_corrections": sum(rejected.values()),
                     "rejection_reasons": str(rejected)},
            diagnostics=tuple(diagnostics) if context.include_details else (),
        )
