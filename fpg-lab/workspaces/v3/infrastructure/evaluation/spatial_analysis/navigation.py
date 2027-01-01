"""Clearance-region portal routing and bounded in-region shortest paths."""

from __future__ import annotations

import heapq

from shapely.geometry import LineString, Point


def inside_distance(region, start, end):
    """Shortest visibility-graph distance in a simple polygon, or None if unsupported."""
    path = inside_path(region, start, end)
    return sum(Point(left).distance(Point(right)) for left, right in zip(path, path[1:])) if path is not None else None


def inside_path(region, start, end):
    """Return a shortest visibility path witness, or None when its bound is exceeded."""
    cover = region.buffer(1e-8)
    if cover.covers(LineString([start, end])):
        return ((float(start.x), float(start.y)), (float(end.x), float(end.y)))
    vertices = list(region.exterior.coords)[:-1]
    if len(vertices) > 128 or region.interiors:
        return None
    points = [start, end, *(Point(x, y) for x, y in vertices)]
    distances = {0: 0.0}
    previous = {}
    queue = [(0.0, 0)]
    while queue:
        distance, index = heapq.heappop(queue)
        if distance != distances.get(index):
            continue
        if index == 1:
            path = [1]
            while path[-1] != 0:
                path.append(previous[path[-1]])
            return tuple((float(points[item].x), float(points[item].y)) for item in reversed(path))
        for target, point in enumerate(points):
            if target == index:
                continue
            step = points[index].distance(point)
            value = distance + step
            if value < distances.get(target, float("inf")) and cover.covers(LineString([points[index], point])):
                distances[target] = value
                previous[target] = index
                heapq.heappush(queue, (value, target))
    return None


def portal_route(source, target, navigation, forbidden=(), penalties=None, *, starts=(), targets=(), excluded_openings=()):
    """Find a shortest measured route over portal states without routing via room centers.

    Room representatives define the source/destination points. Intermediate travel
    uses exact visibility-graph distances within each supported clearance region.
    """
    safe = navigation.get("safe_regions", {})
    portals = navigation.get("portal_centers", {})
    if source not in safe or target not in safe:
        return None
    penalties = penalties or {}
    adjacency = {}
    for (opening_id, left, right), (left_point, right_point) in portals.items():
        if opening_id in excluded_openings:
            continue
        adjacency.setdefault(left, []).append((opening_id, right, Point(left_point), Point(right_point)))
        adjacency.setdefault(right, []).append((opening_id, left, Point(right_point), Point(left_point)))

    start_states = []
    distances = {}
    previous = {}
    queue = []
    start_points = tuple(starts) or tuple((source, index, region.representative_point()) for index, region in enumerate(safe[source]))
    start_coordinates = {}
    target_points = {(room_id, index): point for room_id, index, point in targets}
    for room_id, index, anchor in start_points:
        if room_id != source or index >= len(safe.get(room_id, ())):
            continue
        state = (source, index, "")
        start_coordinates[state] = (float(anchor.x), float(anchor.y))
        distances[state] = (0.0, 0.0)
        heapq.heappush(queue, (0.0, 0.0, state, anchor.x, anchor.y))
        start_states.append(state)
    best = None
    while queue:
        penalty, distance, state, x, y = heapq.heappop(queue)
        if (penalty, distance) != distances.get(state):
            continue
        room_id, region_index, incoming = state
        current = Point(x, y)
        if room_id == target:
            end = target_points.get((target, region_index), safe[target][region_index].representative_point())
            final_distance = inside_distance(safe[target][region_index], current, end)
            if final_distance is not None:
                candidate = (penalty, distance + final_distance, state, end)
                if best is None or candidate[:2] < best[:2]:
                    best = candidate
        for opening_id, nxt, here, across in adjacency.get((room_id, region_index), ()):
            if opening_id == incoming or (nxt[0] in forbidden and nxt[0] != target):
                continue
            travel = inside_distance(safe[room_id][region_index], current, here)
            if travel is None:
                continue
            next_state = (nxt[0], nxt[1], opening_id)
            next_penalty = min(100.0, penalty + (float(penalties.get(nxt[0], 0.0)) if nxt[0] != target else 0.0))
            next_distance = distance + travel + here.distance(across)
            value = (next_penalty, next_distance)
            if value < distances.get(next_state, (float("inf"), float("inf"))):
                distances[next_state] = value
                previous[next_state] = (state, opening_id)
                heapq.heappush(queue, (*value, next_state, across.x, across.y))
    if best is None:
        return None
    penalty, distance, state, _ = best
    goal_state = state
    path_states = [state]
    opening_ids = []
    while state not in start_states:
        state, opening_id = previous[state]
        path_states.append(state)
        opening_ids.append(opening_id)
    rooms = tuple(reversed([item[0] for item in path_states]))
    deduplicated = tuple(room for index, room in enumerate(rooms) if index == 0 or room != rooms[index - 1])
    ordered_states = tuple(reversed(path_states))
    ordered_openings = tuple(reversed(opening_ids))
    witness = [start_coordinates[ordered_states[0]]]
    current_point = Point(witness[0])
    for before, after, opening_id in zip(ordered_states, ordered_states[1:], ordered_openings):
        before_region, after_region = before[:2], after[:2]
        transition = next(((left_point, right_point) for (candidate_id, left, right), (left_point, right_point) in portals.items()
                           if candidate_id == opening_id and left == before_region and right == after_region), None)
        if transition is None:
            transition = next(((right_point, left_point) for (candidate_id, left, right), (left_point, right_point) in portals.items()
                               if candidate_id == opening_id and right == before_region and left == after_region), None)
        if transition is not None:
            here, across = Point(transition[0]), Point(transition[1])
            in_region = inside_path(safe[before[0]][before[1]], current_point, here)
            if in_region is None:
                return None
            witness.extend(in_region[1:])
            witness.append((float(across.x), float(across.y)))
            current_point = across
    final_path = inside_path(safe[target][goal_state[1]], current_point, best[3])
    if final_path is None:
        return None
    witness.extend(final_path[1:])
    compact_witness = tuple(point for index, point in enumerate(witness) if index == 0 or point != witness[index - 1])
    return distance, deduplicated, ordered_openings, penalty, compact_witness


def portal_route_alternatives(source, target, navigation, forbidden=(), penalties=None, *, limit=3):
    """Return up to three distinct bounded portal routes, ordered by route objective."""
    first = portal_route(source, target, navigation, forbidden, penalties)
    if first is None:
        return ()
    routes = {first[2]: first}
    for opening_id in first[2]:
        alternative = portal_route(source, target, navigation, forbidden, penalties,
                                   excluded_openings={opening_id})
        if alternative is not None:
            routes.setdefault(alternative[2], alternative)
        if len(routes) >= limit:
            break
    return tuple(sorted(routes.values(), key=lambda route: (route[3], route[0], route[2]))[:limit])


def portal_reachable(source, target, navigation):
    """Return connectivity established by the clearance-aware portal graph."""
    graph = navigation.get("portal_graph", {})
    starts = [(source, index) for index in range(len(navigation.get("safe_regions", {}).get(source, ())))]
    targets = { (target, index) for index in range(len(navigation.get("safe_regions", {}).get(target, ()))) }
    seen, todo = set(starts), list(starts)
    while todo:
        node = todo.pop()
        if node in targets:
            return True
        for neighbor in graph.get(node, ()):
            if neighbor not in seen:
                seen.add(neighbor)
                todo.append(neighbor)
    return False
