"""Session-local floor traffic: clearance-aware routes and footprint coverage."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from fpg_core.domain import FloorPlan
from fpg_core.geometry_analysis import WalkingNavigation
from pydantic import TypeAdapter
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polylabel, unary_union

RADIUS = 3.0
GRID = 2.0


def _coords(polygon: Mapping[str, Any]) -> list[tuple[float, float]]:
    return [(p["x"], p["y"]) for p in polygon["points"]]


def _line(opening: Mapping[str, Any]) -> LineString:
    return LineString([(opening[k]["x"], opening[k]["y"]) for k in ("start", "end")])


def geometry(plan: Mapping[str, Any]) -> tuple[dict[str, Polygon], Any, Any]:
    """Validate a plan and return rooms, walkable floor, and solid wall segments."""
    boundary = Polygon(_coords(plan["boundary"]))
    if not boundary.is_valid or boundary.area <= 0:
        raise ValueError("Invalid floor boundary")
    rooms: dict[str, Polygon] = {}
    for room in plan["rooms"]:
        room_id = room["id"]
        polygon = Polygon(_coords(room["boundary"]))
        if (
            room_id in rooms
            or not polygon.is_valid
            or polygon.area <= 0
            or not boundary.covers(polygon)
        ):
            raise ValueError(f"Invalid room geometry or duplicate ID: {room_id}")
        if any(polygon.intersection(other).area > 1e-8 for other in rooms.values()):
            raise ValueError(f"Overlapping room: {room_id}")
        rooms[room_id] = polygon
    if not rooms:
        raise ValueError("The floor plan has no rooms")
    wall_lines = unary_union([p.boundary for p in rooms.values()])
    doors = []
    seen = set()
    for opening in plan["openings"]:
        if opening["id"] in seen:
            raise ValueError(f"Duplicate opening: {opening['id']}")
        seen.add(opening["id"])
        line = _line(opening)
        ids = opening["connected_room_ids"]
        if (
            line.length <= 0
            or not ids
            or len(ids) != len(set(ids))
            or any(i not in rooms for i in ids)
        ):
            raise ValueError(f"Invalid opening: {opening['id']}")
        if any(not rooms[i].boundary.buffer(1e-7).covers(line) for i in ids):
            raise ValueError(f"Opening is not on its room walls: {opening['id']}")
        if opening["opening_type"] == "door" and len(ids) == 2:
            doors.append(line)
    walls = wall_lines.difference(unary_union(doors)) if doors else wall_lines
    return rooms, unary_union(list(rooms.values())), walls


def _room_point(room: Polygon, walkable_area: Any) -> tuple[float, float] | None:
    area = room.intersection(walkable_area)
    if area.geom_type == "Polygon":
        parts = [area]
    elif area.geom_type in ("MultiPolygon", "GeometryCollection"):
        parts = [part for part in area.geoms if part.geom_type == "Polygon"]
    else:
        return None
    parts = [part for part in parts if part.area > 0]
    if not parts:
        return None
    point = polylabel(max(parts, key=lambda part: part.area), tolerance=0.25)
    return point.x, point.y


def preset_trips(plan: Mapping[str, Any]) -> list[tuple[str, str]]:
    by_type: dict[str, list[str]] = {}
    for room in plan["rooms"]:
        by_type.setdefault(room["room_type"], []).append(room["id"])
    pairs: list[tuple[str, str]] = []
    for source_type, destination_type in (
        ("veranda", "living_room"),
        ("veranda", "kitchen"),
        ("kitchen", "dining_room"),
        ("living_room", "dining_room"),
    ):
        pairs.extend(
            (source, dest)
            for source in by_type.get(source_type, [])
            for dest in by_type.get(destination_type, [])
        )
    for bedroom in by_type.get("bedroom", []):
        pairs.append((bedroom, "@closest_bathroom"))
        pairs.extend((bedroom, kitchen) for kitchen in by_type.get("kitchen", []))
    return pairs


def simulate(plan: Mapping[str, Any], trips: Sequence[tuple[str, str]] | None = None) -> dict:
    rooms, floor, walls = geometry(plan)
    navigation = WalkingNavigation(TypeAdapter(FloorPlan).validate_python(plan), RADIUS)
    bathroom_ids = sorted(
        r["id"] for r in plan["rooms"] if r["room_type"] in ("bathroom", "attached_bathroom")
    )
    routes, failures = [], []
    for source, requested in trips if trips is not None else preset_trips(plan):
        destinations = bathroom_ids if requested == "@closest_bathroom" else [requested]
        candidates = []
        for dest in destinations:
            route = navigation.route(source, dest)
            if route.distance is not None:
                points = list(route.points)
                candidates.append((route.distance, dest, points))
        if not candidates:
            failures.append(
                {
                    "source": source,
                    "destination": requested,
                    "reason": f"No route with {2 * RADIUS:g}-unit clearance",
                }
            )
            continue
        length, dest, points = min(candidates, key=lambda item: (item[0], item[1]))
        routes.append(
            {
                "source": source,
                "destination": dest,
                "length": length,
                "points": points,
                "footprint": LineString(points).buffer(RADIUS),
            }
        )
    heatmap, summaries = _heatmap(rooms, floor, routes)
    present = {room["room_type"] for room in plan["rooms"]}
    missing = [
        kind
        for kind in ("veranda", "living_room", "kitchen", "dining_room", "bedroom")
        if kind not in present
    ]
    if not present.intersection({"bathroom", "attached_bathroom"}):
        missing.append("bathroom")
    return {
        "routes": routes,
        "failures": failures,
        "heatmap": heatmap,
        "rooms": summaries,
        "missing_room_types": missing if trips is None else [],
    }


def _heatmap(rooms: dict[str, Polygon], floor: Any, routes: list[dict]) -> tuple[dict, list]:
    minx, miny, maxx, maxy = floor.bounds
    xs = [minx + GRID * (i + 0.5) for i in range(math.ceil((maxx - minx) / GRID))]
    ys = [miny + GRID * (i + 0.5) for i in range(math.ceil((maxy - miny) / GRID))]
    z = []
    totals = {key: [0.0, 0.0, 0.0, 0.0] for key in rooms}
    footprints = [r["footprint"] for r in routes]
    for y in ys:
        row: list[float | None] = []
        for x in xs:
            cell = box(x - GRID / 2, y - GRID / 2, x + GRID / 2, y + GRID / 2)
            inside = cell.intersection(floor)
            if inside.area < 1e-9:
                row.append(None)
                continue
            value = sum(
                inside.intersection(p).area / inside.area
                for p in footprints
                if inside.intersects(p)
            )
            row.append(value)
            for key, room in rooms.items():
                part = cell.intersection(room)
                if part.area:
                    traffic = sum(
                        part.intersection(p).area / part.area
                        for p in footprints
                        if part.intersects(p)
                    )
                    total = totals[key]
                    total[0] += traffic * part.area
                    total[1] = max(total[1], traffic)
                    total[2] += part.area
                    covered = unary_union([p for p in footprints if part.intersects(p)])
                    total[3] += part.difference(covered).area
        z.append(row)
    summaries = [
        {"id": key, "mean": v[0] / v[2], "peak": v[1], "untouched_percent": 100 * v[3] / v[2]}
        for key, v in totals.items()
        if v[2]
    ]
    return {"x": xs, "y": ys, "z": z}, summaries
