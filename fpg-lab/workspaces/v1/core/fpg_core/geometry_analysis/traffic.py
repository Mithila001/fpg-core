"""Clearance-aware room-to-room walking routes."""

from __future__ import annotations

import heapq
import math
from collections.abc import Mapping
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polylabel, unary_union
from shapely.strtree import STRtree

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
        self._rooms = rooms
        self._room_ids = tuple(rooms)
        self._room_index = STRtree(list(rooms.values()))
        self._edge_rooms: dict[tuple[int, int], frozenset[str]] = {}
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

    def traversed_room_ids(self, route: WalkingRoute) -> tuple[str, ...]:
        """Rooms whose interiors the route centerline enters, including endpoints."""
        if len(route.points) < 2:
            return ()
        return tuple(sorted(self._interior_rooms(LineString(route.points))))

    def _interior_rooms(self, line: LineString) -> frozenset[str]:
        result = set()
        for index in self._room_index.query(line, predicate="intersects"):
            room_id = self._room_ids[int(index)]
            room = self._rooms[room_id]
            # Touching or following a shared boundary is not a room traversal.
            if line.intersection(room).difference(room.boundary).length > 1e-6:
                result.add(room_id)
        return frozenset(result)

    def _edge_room_ids(self, a: int, b: int) -> frozenset[str]:
        key = (min(a, b), max(a, b))
        if key not in self._edge_rooms:
            self._edge_rooms[key] = self._interior_rooms(
                LineString([self._vertices[a], self._vertices[b]])
            )
        return self._edge_rooms[key]

    def route_with_penalties(
        self,
        source_id: str,
        destination_id: str,
        room_penalties: Mapping[str, float],
    ) -> WalkingRoute:
        """Minimize capped cumulative room-entry penalty, then walking distance.

        Each intermediate room is charged at most once per trip, endpoints are
        free, and a total of 100 points represents the worst privacy score.
        Search the existing clearance-aware visibility graph, not the room
        adjacency graph: every returned segment must remain walkable.
        """
        for room_id, value in room_penalties.items():
            if room_id not in self._rooms or not math.isfinite(value) or not 0 <= value <= 100:
                raise ValueError("Room penalties require known room IDs and finite values in 0..100")
        shortest = self.route(source_id, destination_id)
        if shortest.distance is None:
            return shortest
        costs = {
            room_id: float(value) for room_id, value in sorted(room_penalties.items())
            if value > 0 and room_id not in (source_id, destination_id)
        }
        if not costs:
            return shortest
        shortest_cost = min(100.0, math.fsum(
            costs.get(room_id, 0.0) for room_id in self.traversed_room_ids(shortest)
        ))
        if shortest_cost == 0:
            return shortest

        # A vertex alone is insufficient: an already charged room must not
        # incur another penalty for the next edge. Keep nondominated labels
        # keyed by the visited-room bitmask. The shortest ordinary route is a
        # bound: labels that cannot improve its privacy are never expanded.
        bits = {room_id: 1 << i for i, room_id in enumerate(costs)}
        bit_costs = tuple((bits[room_id], value) for room_id, value in costs.items())
        mask_costs = {0: 0.0}

        def penalty(mask: int) -> float:
            if mask not in mask_costs:
                mask_costs[mask] = min(100.0, math.fsum(
                    value for bit, value in bit_costs if mask & bit
                ))
            return mask_costs[mask]

        source = self._vertices.index(self._points[source_id])
        target = self._vertices.index(self._points[destination_id])
        labels: list[dict[int, float]] = [{} for _ in self._vertices]
        labels[source][0] = 0.0
        previous: dict[tuple[int, int], tuple[int, int]] = {}
        queue = [(0.0, 0.0, source, 0)]
        while queue:
            cost, distance, node, mask = heapq.heappop(queue)
            if labels[node].get(mask) != distance:
                continue
            if node == target:
                state = (node, mask)
                path = [node]
                while state != (source, 0):
                    state = previous[state]
                    path.append(state[0])
                return WalkingRoute(
                    source_id, destination_id, distance, shortest.direct_distance,
                    tuple(self._vertices[i] for i in reversed(path)),
                )
            for neighbor, weight in self._graph[node]:
                next_mask = mask
                for room_id in self._edge_room_ids(node, neighbor):
                    next_mask |= bits.get(room_id, 0)
                next_cost = penalty(next_mask)
                if next_cost >= shortest_cost:
                    continue
                candidate = distance + weight
                other = labels[neighbor]
                # A shorter label that has already paid for only a subset of
                # rooms can dominate this label under every future extension.
                if any((old & next_mask) == old and length <= candidate
                       for old, length in other.items()):
                    continue
                for old, length in tuple(other.items()):
                    if (old & next_mask) == next_mask and candidate <= length:
                        del other[old]
                other[next_mask] = candidate
                previous[neighbor, next_mask] = (node, mask)
                heapq.heappush(queue, (next_cost, candidate, neighbor, next_mask))
        # No privacy improvement exists. The original route is the shortest
        # among equally scoring alternatives, including veranda/zero-score trips.
        return shortest
