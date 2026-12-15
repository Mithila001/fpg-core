"""Clearance-aware room-to-room walking routes."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polylabel, unary_union

from ..domain import FloorPlan, OpeningPurpose, OpeningType


@dataclass(frozen=True, slots=True)
class WalkingRoute:
    source_id: str
    destination_id: str
    distance: float | None
    direct_distance: float | None
    points: tuple[tuple[float, float], ...] = ()
    reason: str | None = None


class WalkingNavigation:
    """Build one visibility graph for a canonical floor plan and clearance radius."""

    def __init__(self, plan: FloorPlan, clearance: float = 3.0) -> None:
        if (
            isinstance(clearance, bool)
            or not math.isfinite(clearance)
            or clearance <= 0
        ):
            raise ValueError("Walking clearance must be positive and finite")
        boundary = Polygon([(p.x, p.y) for p in plan.boundary.points])
        if not boundary.is_valid or boundary.area <= 0:
            raise ValueError("Invalid floor boundary")
        rooms: dict[str, Polygon] = {}
        for room in plan.rooms:
            polygon = Polygon([(p.x, p.y) for p in room.boundary.points])
            if (
                room.id in rooms
                or not polygon.is_valid
                or polygon.area <= 0
                or not boundary.covers(polygon)
            ):
                raise ValueError(f"Invalid room geometry or duplicate ID: {room.id}")
            if any(polygon.intersection(other).area > 1e-8 for other in rooms.values()):
                raise ValueError(f"Overlapping room: {room.id}")
            rooms[room.id] = polygon
        if not rooms:
            raise ValueError("The floor plan has no rooms")
        doors = []
        seen = set()
        for opening in plan.openings:
            line = LineString(
                [(opening.start.x, opening.start.y), (opening.end.x, opening.end.y)]
            )
            ids = opening.connected_room_ids
            if (
                opening.id in seen
                or line.length <= 0
                or not ids
                or len(ids) != len(set(ids))
                or any(i not in rooms for i in ids)
                or any(not rooms[i].boundary.buffer(1e-7).covers(line) for i in ids)
            ):
                raise ValueError(f"Invalid opening: {opening.id}")
            seen.add(opening.id)
            if (
                opening.opening_type is OpeningType.DOOR
                and opening.purpose in {OpeningPurpose.ROOM_CONNECTION, OpeningPurpose.CASED_OPENING, OpeningPurpose.MAIN_ENTRANCE}
                and len(ids) == 2
            ):
                doors.append(line)
        floor = unary_union(list(rooms.values()))
        walls = unary_union([room.boundary for room in rooms.values()])
        if doors:
            walls = walls.difference(unary_union(doors))
        # A tiny margin keeps the walking footprint off solid walls.
        area = floor.difference(
            walls.buffer(clearance + 0.001, cap_style="square", join_style="mitre")
        )
        self._points = {}
        for room_id, room in rooms.items():
            intersection = room.intersection(area)
            parts = (
                [intersection]
                if intersection.geom_type == "Polygon"
                else [
                    part
                    for part in getattr(intersection, "geoms", ())
                    if part.geom_type == "Polygon"
                ]
            )
            parts = [part for part in parts if part.area > 0]
            if parts:
                point = polylabel(
                    max(parts, key=lambda part: part.area), tolerance=0.25
                )
                self._points[room_id] = (point.x, point.y)
        polygons = (
            [area]
            if area.geom_type == "Polygon"
            else [p for p in getattr(area, "geoms", ()) if p.geom_type == "Polygon"]
        )
        corners = [
            (float(x), float(y))
            for polygon in polygons
            for ring in [polygon.exterior, *polygon.interiors]
            for x, y in list(ring.coords)[:-1]
        ]
        self._vertices = list(dict.fromkeys([*self._points.values(), *corners]))
        self._graph: list[list[tuple[int, float]]] = [[] for _ in self._vertices]
        # ponytail: visibility edges scale quadratically; use a spatial index for larger plans.
        for i, a in enumerate(self._vertices):
            if not area.covers(Point(a)):
                continue
            for j in range(i):
                b = self._vertices[j]
                if area.covers(LineString([a, b])):
                    distance = math.dist(a, b)
                    self._graph[i].append((j, distance))
                    self._graph[j].append((i, distance))

    def route(self, source_id: str, destination_id: str) -> WalkingRoute:
        start, end = self._points.get(source_id), self._points.get(destination_id)
        if start is None or end is None or source_id == destination_id:
            return WalkingRoute(
                source_id,
                destination_id,
                None,
                None,
                reason="No walkable room reference point",
            )
        source, target = self._vertices.index(start), self._vertices.index(end)
        queue = [(0.0, source)]
        distances = {source: 0.0}
        previous: dict[int, int] = {}
        while queue:
            distance, node = heapq.heappop(queue)
            if distance != distances[node]:
                continue
            if node == target:
                path = [node]
                while path[-1] != source:
                    path.append(previous[path[-1]])
                return WalkingRoute(
                    source_id,
                    destination_id,
                    distance,
                    math.dist(start, end),
                    tuple(self._vertices[i] for i in reversed(path)),
                )
            for neighbor, weight in self._graph[node]:
                candidate = distance + weight
                if candidate < distances.get(neighbor, math.inf):
                    distances[neighbor] = candidate
                    previous[neighbor] = node
                    heapq.heappush(queue, (candidate, neighbor))
        return WalkingRoute(
            source_id,
            destination_id,
            None,
            math.dist(start, end),
            reason="No route with the requested clearance",
        )
