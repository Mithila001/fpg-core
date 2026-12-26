from __future__ import annotations

import math

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from ...domain import RoomRole, RoomType
from ...geometry_analysis import lines, shared_boundary
from ..config import VerandaExpansionConfig
from ..contracts import FloorPlanProcessor, ProcessorOutcome, ProcessorStatus
from ..geometry import from_shapely, to_shapely
from ..protection import candidate_protection


class VerandaExpansionProcessor(FloorPlanProcessor):
    processor_id = "veranda_expansion"
    description = "Extend verandas along their shared living-room walls."
    config_type = VerandaExpansionConfig

    def is_applicable(self, floor_plan, context, config):
        return config.enabled and context.specification is not None, "disabled or room specification is unavailable"

    def process(self, floor_plan, context, config):
        tolerance = context.numeric.tolerance
        rooms = sorted((r for r in floor_plan.rooms if r.role is RoomRole.STANDARD),
                       key=lambda r: str(r.id))
        shapes = {room.id: to_shapely(room.boundary) for room in rooms}
        allowed = to_shapely(floor_plan.boundary).buffer(tolerance)
        affected = []
        for veranda in (r for r in rooms if r.room_type is RoomType.VERANDA):
            for living in (r for r in rooms if r.room_type is RoomType.LIVING_ROOM):
                # Simplifying removes redundant collinear vertices from wall endpoints.
                living_shape = shapes[living.id].simplify(0)
                coords = list(living_shape.exterior.coords)
                for a, b in zip(coords, coords[1:], strict=False):
                    horizontal = abs(a[1] - b[1]) <= tolerance
                    if not horizontal and abs(a[0] - b[0]) > tolerance:
                        continue
                    axis = 0 if horizontal else 1
                    wall = LineString((a, b))
                    low, high = sorted((a[axis], b[axis]))
                    for direction, endpoint in ((-1, low), (1, high)):
                        current = shapes[veranda.id]
                        contact = shared_boundary(current, living_shape).intersection(wall)
                        contacts = [line for line in lines(contact) if line.length > tolerance]
                        if contacts:
                            start = current.bounds[axis if direction < 0 else axis + 2]
                            # Expansion must continue the contact at the veranda's end.
                            if not any(abs(line.bounds[axis if direction < 0 else axis + 2] - start) <= tolerance
                                       for line in contacts):
                                continue
                        else:
                            start = high if direction < 0 else low
                            corner = a if abs(a[axis] - start) <= tolerance else b
                            if (shared_boundary(current, living_shape).length <= tolerance
                                    or current.boundary.distance(Point(corner)) > tolerance):
                                continue
                        distance = direction * (endpoint - start)
                        if distance <= tolerance:
                            continue
                        bounds = current.bounds
                        edge = (LineString(((start, bounds[1]), (start, bounds[3]))) if horizontal
                                else LineString(((bounds[0], start), (bounds[2], start))))
                        section_geometry = current.intersection(edge)
                        if not contacts:
                            section_geometry = section_geometry.difference(living_shape)
                        sections = [line for line in lines(section_geometry)
                                    if line.length > tolerance]
                        if not contacts:
                            sections = [line for line in sections
                                        if line.distance(Point(corner)) <= tolerance]
                        sections = [line for line in sections
                                    if line.length + tolerance >= config.min_expansion_width]
                        if not sections:
                            continue

                        def candidate(amount, start=start, direction=direction, sections=sections,
                                      horizontal=horizontal, current=current):
                            end = start + direction * amount
                            patches = []
                            for section in sections:
                                x1, y1, x2, y2 = section.bounds
                                patches.append(box(min(start, end), y1, max(start, end), y2)
                                               if horizontal else
                                               box(x1, min(start, end), x2, max(start, end)))
                            return unary_union([current, *patches]).simplify(0)

                        def valid(shape, veranda=veranda, shapes=shapes, rooms=rooms,
                                  tolerance=tolerance, allowed=allowed, floor_plan=floor_plan,
                                  context=context, config=config):
                            if (not isinstance(shape, Polygon) or not shape.is_valid or shape.interiors
                                    or not allowed.covers(shape)
                                    or any(shape.intersection(shapes[r.id]).area > tolerance
                                           for r in rooms if r.id != veranda.id)):
                                return False
                            proposed = dict(shapes)
                            proposed[veranda.id] = shape
                            return candidate_protection(
                                floor_plan, context, shapes, proposed, veranda.id,
                                area_excess=config.max_area_excess,
                                width_excess=config.max_width_excess) is None

                        grid = context.numeric.grid_size
                        first = math.floor((endpoint + tolerance) / grid) if direction > 0 else math.ceil((endpoint - tolerance) / grid)
                        last = math.floor((start + tolerance) / grid) if direction > 0 else math.ceil((start - tolerance) / grid)
                        lo = 0.0
                        # ponytail: linear grid scan scales with wall length; use indexed geometric bounds for very fine grids.
                        for index in range(first, last, -direction):
                            amount = direction * (index * grid - start)
                            if amount > tolerance and valid(candidate(amount)):
                                lo = amount
                                break
                        if lo > tolerance:
                            updated = candidate(lo)
                            shapes[veranda.id] = updated
                            veranda.boundary = from_shapely(updated, tolerance)
                            if veranda.id not in affected:
                                affected.append(veranda.id)
        return ProcessorOutcome(
            ProcessorStatus.CHANGED if affected else ProcessorStatus.NO_CHANGE,
            "veranda expansion complete", tuple(affected))
