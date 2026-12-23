"""Adapt saved P-03-A traffic diagnostics for the V-01-A viewer."""

from math import hypot

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from experiments.p_series.p03a.evaluation_view import evaluation_rows, route_rows


def _point_key(point):
    return tuple(round(value / 0.1) for value in point)


def _segment_key(start, end):
    return tuple(sorted((_point_key(start), _point_key(end))))


def _offset_route(points, offsets):
    """Apply bounded lane offsets with averaged corner joins."""
    segments = []
    for start, end in zip(points, points[1:]):
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = hypot(dx, dy)
        segments.append(((-dy / length, dx / length) if length else (0, 0)))
    shifted = []
    for index, point in enumerate(points):
        adjacent = ([segments[index - 1]] if index else []) + (
            [segments[index]] if index < len(segments) else []
        )
        nx, ny = (sum(v[0] for v in adjacent), sum(v[1] for v in adjacent))
        length = hypot(nx, ny)
        if length:
            nx, ny = nx / length, ny / length
            scale = min(2.0, 1 / max(0.5, abs(nx * adjacent[0][0] + ny * adjacent[0][1])))
            distance = offsets[index] * scale
        else:
            nx = ny = distance = 0
        shifted.append([point[0] + nx * distance, point[1] + ny * distance])
    return shifted


def _round_display_path(points, units, walkable):
    """Trim corners with local quadratic curves, only where the stroke fits."""
    if walkable is None or walkable.is_empty or len(points) < 3:
        return points
    result = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        incoming = hypot(a[0] - b[0], a[1] - b[1])
        outgoing = hypot(c[0] - b[0], c[1] - b[1])
        trim = min(0.35 * units, incoming * 0.4, outgoing * 0.4)
        accepted = None
        while trim >= 0.035 * units:
            start = [b[i] + (a[i] - b[i]) * trim / incoming for i in range(2)]
            end = [b[i] + (c[i] - b[i]) * trim / outgoing for i in range(2)]
            curve = [
                [(1 - f) ** 2 * start[i] + 2 * f * (1 - f) * b[i] + f ** 2 * end[i]
                 for i in range(2)]
                for f in (j / 12 for j in range(13))
            ]
            # Allow for the widest highlighted stroke (5 cm).
            if walkable.covers(LineString(curve).buffer(0.025 * units)):
                accepted = curve
                break
            trim *= 0.5
        result.extend(accepted if accepted is not None else [b])
    result.append(points[-1])
    return result


def traffic_payload(case, rooms, geometry=None):
    """Return display routes and a concise unavailable reason when absent."""
    row = evaluation_rows(case).get("architectural_floor_traffic_quality") or {}
    payload = row.get("visualization_payload") or {}
    if row.get("status") != "completed" or not payload:
        status = row.get("status") or case.get("evaluation_status") or "not collected"
        return {"available": False, "message": f"Traffic routes unavailable ({status})."}

    routes = route_rows(payload)
    names = {room["id"]: room.get("label") or room.get("name") or room["id"]
             for room in rooms}
    valid = []
    for route in routes:
        points = route.get("points")
        if not isinstance(points, list) or len(points) < 2:
            continue
        if not all(isinstance(point, (list, tuple)) and len(point) == 2
                   and all(isinstance(value, (int, float)) for value in point)
                   for point in points):
            continue
        source, destination = route.get("source_id"), route.get("destination_id")
        valid.append({
            "source_id": source, "destination_id": destination,
            "name": f"{names.get(source, source)} → {names.get(destination, destination)}",
            "points": [list(point) for point in points],
            "distance": route.get("distance"), "score": route.get("score"),
            "rule_id": route.get("rule_id"),
        })
    if not valid:
        return {"available": False, "message": "No complete walking routes were saved."}

    memberships = {}
    for index, route in enumerate(valid):
        for start, end in zip(route["points"], route["points"][1:]):
            memberships.setdefault(_segment_key(start, end), set()).add(index)
    route_offsets = [[] for _ in valid]
    for route_index, route in enumerate(valid):
        for point_index, (start, end) in enumerate(zip(route["points"], route["points"][1:])):
            segment = _segment_key(start, end)
            group = sorted(memberships[segment])
            lane = group.index(route_index) - (len(group) - 1) / 2
            orientation = 1 if _point_key(start) <= _point_key(end) else -1
            # Keep the offsets modest so narrow doors remain visually plausible.
            offset = max(-1.2, min(1.2, lane * 0.8 * orientation)) if len(group) > 1 else 0
            if point_index == 0:
                route_offsets[route_index].append(offset)
            else:
                route_offsets[route_index][-1] = (route_offsets[route_index][-1] + offset) / 2
            route_offsets[route_index].append(offset)
    walkable = None
    units = (geometry or {}).get("units", 10)
    if geometry and geometry.get("foundation_footprints"):
        def polygon(footprint):
            return Polygon(footprint["ring"], footprint.get("holes", []))
        floor = unary_union([polygon(f) for f in geometry["foundation_footprints"]])
        walls = unary_union([polygon(f) for f in geometry.get("wall_footprints", [])
                             if f["bottom"] <= 0.021 < f["bottom"] + f["height"]])
        walkable = floor.difference(walls)
    for route, offsets in zip(valid, route_offsets):
        shifted = _offset_route(route["points"], offsets)
        route["display_points"] = _round_display_path(shifted, units, walkable)
    return {"available": True, "routes": valid}
