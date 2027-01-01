"""Mandatory circulation evaluation."""

from collections import deque
from dataclasses import replace
from shapely.affinity import translate
from shapely.geometry import LineString, Point
from ..domain import RoomType
from ..spatial_analysis.geometry import _grid_rectangle
from ..spatial_analysis.navigation import portal_route
from .common import _finding, _rr


def _routing_checks(candidate, req, policy, valid, matched, hallways, *, with_facts=False):
    """Portal routing uses actual validated openings and square-body eroded room regions."""
    half_width = float(policy.data["rules"]["circulation"]["pedestrian_footprint_width"]) / 2
    safe = {}
    tolerance = float(policy.data["numeric"]["distance_uncertainty"])
    uncertain_geometry = False
    for room_id, shape in valid.items():
        eroded = shape.buffer(-half_width, join_style="mitre")
        parts = list(eroded.geoms) if eroded.geom_type == "MultiPolygon" else ([eroded] if not eroded.is_empty else [])
        safe[room_id] = [part for part in parts if part.area > 1e-8]
        if not safe[room_id]:
            witness, complete = _grid_rectangle(shape, 2 * half_width)
            uncertain_geometry |= witness is not None or not complete
        elif len(safe[room_id]) > 64:
            uncertain_geometry = True
        else:
            uncertain_geometry |= any(a.distance(b) <= tolerance for i, a in enumerate(safe[room_id]) for b in safe[room_id][i+1:])
    nodes = {(room_id, index) for room_id, parts in safe.items() for index, _ in enumerate(parts)}
    graph = {node: set() for node in nodes}
    navigable_openings = set()
    portal_edges = {}
    portal_centers = {}
    for opening in candidate.openings:
        if opening.id not in matched or opening.kind.value == "window" or opening.role.value == "vehicle_access":
            continue
        if len(opening.rooms) != 2:
            continue
        p, q = opening.segment
        x0, y0, x1, y1 = float(p.x), float(p.y), float(q.x), float(q.y)
        opening_line = LineString([(x0, y0), (x1, y1)])
        if abs(opening_line.length - 2 * half_width) <= tolerance:
            uncertain_geometry = True
        if opening_line.length < 2 * half_width:
            continue
        # The footprint centre must remain at least half its width from each end.
        start = opening_line.interpolate(half_width)
        end = opening_line.interpolate(opening_line.length - half_width)
        feasible = LineString([start, end]) if not start.equals(end) else start
        vertical = abs(x0 - x1) < 1e-8
        dx, dy = (half_width, 0) if vertical else (0, half_width)
        a, b = opening.rooms
        for ia, pa in enumerate(safe.get(a, [])):
            for ib, pb in enumerate(safe.get(b, [])):
                for sign in (-1, 1):
                    left = translate(pa.buffer(1e-8), xoff=sign * dx, yoff=sign * dy)
                    right = translate(pb.buffer(1e-8), xoff=-sign * dx, yoff=-sign * dy)
                    intersection = feasible.intersection(left).intersection(right)
                    if not intersection.is_empty:
                        cross = intersection.representative_point()
                        portal_centers[(opening.id, (a, ia), (b, ib))] = ((cross.x-sign*dx, cross.y-sign*dy), (cross.x+sign*dx, cross.y+sign*dy))
                        graph[(a, ia)].add((b, ib))
                        graph[(b, ib)].add((a, ia))
                        navigable_openings.add(opening.id)
                        portal_edges.setdefault(opening.id, set()).add(((a, ia), (b, ib)))
                        break
    main_candidates = [opening for opening in candidate.openings if opening.role.value == "main_entrance"]
    main = main_candidates[0] if len(main_candidates) == 1 and main_candidates[0].id in matched and main_candidates[0].rooms else None
    entrance_ambiguous = len(main_candidates) != 1
    starts = set()
    if main and main.rooms:
        owner = main.rooms[0]
        p, q = main.segment
        line = LineString([(float(p.x), float(p.y)), (float(q.x), float(q.y))])
        if abs(line.length - 2 * half_width) <= tolerance:
            uncertain_geometry = True
        if line.length >= 2 * half_width:
            start = line.interpolate(half_width)
            end = line.interpolate(line.length - half_width)
            feasible = LineString([start, end]) if not start.equals(end) else start
            vertical = abs(float(p.x) - float(q.x)) < 1e-8
            dx, dy = (half_width, 0) if vertical else (0, half_width)
            for index, part in enumerate(safe.get(owner, [])):
                if any(not feasible.intersection(translate(part.buffer(1e-8), xoff=sign * dx, yoff=sign * dy)).is_empty for sign in (-1, 1)):
                    starts.add((owner, index))
    entrance_blocked = entrance_ambiguous or not starts
    results = []
    failures = []
    reachable = set(starts)
    queue = deque(starts)
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, ()):
            if nxt not in reachable:
                reachable.add(nxt)
                queue.append(nxt)
    for room in req.rooms:
        if room.type in {RoomType.VERANDA, RoomType.GARAGE}:
            continue
        targets = {(room.id, index) for index in range(len(safe.get(room.id, [])))}
        if targets and not targets & reachable:
            failures.append(_finding("CI-01", "REQUIRED_ROOM_UNREACHABLE", "No clearance-aware route through validated pedestrian portals reaches the required room.", (room.id, main.id if main else ""), None, "reachable from main entrance"))
        elif not targets:
            failures.append(_finding("CI-01", "NO_WALKABLE_PRIMARY_REGION", "Required room has no region that admits the modeled walking footprint.", (room.id,), None, f"{2 * half_width:g}-unit square footprint"))
    results.append(_rr("CI-01", failures, status="blocked" if entrance_blocked else None,
                       reason="main entrance prerequisite is absent, ambiguous, or unusable" if entrance_blocked else None))
    failures = []
    communal = [room.id for room in candidate.rooms if room.type in {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM, RoomType.BATHROOM}]
    private_types = set(policy.data["rules"]["circulation"]["private_intermediate_types"])
    private = {room.id for room in candidate.rooms if room.type.value in private_types}
    entry_owner = main.rooms[0] if main and main.rooms else None
    targets = [room_id for room_id in communal if room_id != entry_owner]
    if starts and targets:
        # Restricted search removes private intermediate rooms; targets themselves remain allowed.
        permitted = set(graph) - {(rid, idx) for rid in private - set(targets) for idx in range(len(safe.get(rid, [])))}
        permitted |= set(starts)
        restricted = set(starts) & permitted
        todo = deque(restricted)
        seen = set(restricted)
        while todo:
            node = todo.popleft()
            if node[0] in private and node not in starts:
                continue
            for nxt in graph.get(node, ()):
                if nxt in permitted and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        for rid in targets:
            if not any((rid, idx) in seen for idx in range(len(safe.get(rid, [])))):
                failures.append(_finding("CI-02", "NO_PRIVACY_COMPLIANT_COMMUNAL_ROUTE", "No route from the main entrance to this destination avoids private intermediate rooms.", (rid,)))
    elif targets:
        failures.append(_finding("CI-02", "COMMUNAL_ROUTE_UNPROVEN", "A usable entrance could not be established."))
    results.append(_rr("CI-02", failures,
                       status="not_applicable" if not targets else "blocked" if entrance_blocked else None,
                       reason="main entrance prerequisite is absent, ambiguous, or unusable" if targets and entrance_blocked else None))
    failures = []
    commons = [room.id for room in candidate.rooms if room.type == RoomType.BATHROOM]
    for room in candidate.rooms:
        if room.type != RoomType.BEDROOM:
            continue
        owned_ensuite = any(
            other.type == RoomType.ATTACHED_BATHROOM
            and other.attached_to == room.id
            and any(
                opening.role.value == "connection"
                and set(opening.rooms) == {room.id, other.id}
                and opening.id in matched
                for opening in candidate.openings
            )
            and any(
                (room.id, owner_index) in graph
                and (other.id, bath_index) in graph[(room.id, owner_index)]
                for owner_index in range(len(safe.get(room.id, [])))
                for bath_index in range(len(safe.get(other.id, [])))
            )
            for other in candidate.rooms
        )
        targets = commons
        if owned_ensuite:
            continue
        permitted = set(graph)
        forbidden = {item.id for item in candidate.rooms if item.type.value in private_types and item.id != room.id and item.id not in targets}
        permitted -= {(rid, idx) for rid in forbidden for idx in range(len(safe.get(rid, [])))}
        source_nodes = {(room.id, idx) for idx in range(len(safe.get(room.id, [])))} & permitted
        seen = set(source_nodes)
        todo = deque(source_nodes)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt in permitted and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        if not targets or not any((target, idx) in seen for target in targets for idx in range(len(safe.get(target, [])))):
            failures.append(_finding("CI-03", "BEDROOM_COMMON_BATH_UNREACHABLE", "Bedroom cannot reach an eligible common bathroom through actual portals.", (room.id, *targets)))
    for source in (room.id for room in candidate.rooms if room.type in {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM}):
        seen = {(source, idx) for idx in range(len(safe.get(source, [])))}
        todo = deque(seen)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt[0] in private and nxt[0] not in commons:
                    continue
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        if commons and not any((target, idx) in seen for target in commons for idx in range(len(safe.get(target, [])))):
            failures.append(_finding("CI-03", "COMMUNAL_COMMON_BATH_UNREACHABLE", "Communal room cannot reach a common bathroom without crossing private rooms.", (source, *commons)))
    if not commons:
        failures.append(_finding("CI-03", "NO_COMMON_BATHROOM", "No common bathroom is available."))
    results.append(_rr("CI-03", failures))
    failures = []
    kitchens = [room.id for room in candidate.rooms if room.type == RoomType.KITCHEN]
    dining = [room.id for room in candidate.rooms if room.type == RoomType.DINING_ROOM]
    for source in kitchens:
        source_nodes = {(source, idx) for idx in range(len(safe.get(source, [])))}
        seen = set(source_nodes)
        todo = deque(source_nodes)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt[0] not in private and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        for target in dining:
            if not any((target, idx) in seen for idx in range(len(safe.get(target, [])))):
                failures.append(_finding("CI-04", "KITCHEN_DINING_UNREACHABLE", "Kitchen and dining room lack a clearance-aware portal route.", (source, target)))
    results.append(_rr("CI-04", failures, status="not_applicable" if not kitchens or not dining else None))
    if uncertain_geometry:
        results = [replace(item, status="undetermined", findings=(),
                           reason="A clearance region or portal is numerically ambiguous, or its bounded search was incomplete.")
                   if item.status == "fail" and not any(f.code == "NO_COMMON_BATHROOM" for f in item.findings)
                   else item for item in results]
    failures = [_finding("CI-05", "HALLWAY_CLEARANCE_TOO_NARROW", reason, (room_id,), None,
                         policy.data["rules"]["circulation"]["hallway_clear_width"], "project units")
                for room_id, (status, reason, _) in hallways.items() if status == "fail"]
    blocked = [room_id for room_id, (status, _, _) in hallways.items() if status == "undetermined"]
    results.append(_rr("CI-05", failures, status="undetermined" if blocked and not failures else "not_applicable" if not hallways else None,
                       measurements=hallways, reason="hallway clearance could not be established" if blocked and not failures else None))
    if with_facts:
        return results, {"safe_regions": safe, "portal_graph": graph, "entrance_nodes": frozenset(starts),
                         "navigable_openings": frozenset(navigable_openings), "portal_edges": portal_edges, "portal_centers": portal_centers}
    return results


def _service_route_facts(candidate, matched, navigation, policy):
    """Measure service-entry routes from the actual portal into kitchen regions."""
    safe = navigation["safe_regions"]
    by_id = {room.id: room for room in candidate.rooms}
    kitchens = [room for room in candidate.rooms if room.type == RoomType.KITCHEN]
    width = float(policy.data["rules"]["circulation"]["pedestrian_footprint_width"])
    output = {}
    for opening in candidate.openings:
        if opening.id not in matched or opening.role.value != "secondary_entrance" or len(opening.rooms) != 1:
            continue
        owner = opening.rooms[0]
        if owner not in by_id:
            output[opening.id] = {"reachable": False, "distance_proxy": None, "assurance": "unavailable"}
            continue
        p, q = opening.segment
        x0, y0, x1, y1 = float(p.x), float(p.y), float(q.x), float(q.y)
        line = LineString([(x0, y0), (x1, y1)])
        starts = []
        if line.length >= width:
            first, last = line.interpolate(width / 2), line.interpolate(line.length - width / 2)
            feasible = first if first.equals(last) else LineString([first, last])
            dx, dy = (width / 2, 0) if abs(x0-x1) < 1e-8 else (0, width / 2)
            for index, region in enumerate(safe.get(owner, ())):
                for sign in (-1, 1):
                    intersection = feasible.intersection(translate(region.buffer(1e-8), xoff=sign*dx, yoff=sign*dy))
                    if not intersection.is_empty:
                        starts.append((owner, index, intersection.representative_point()))
                        break
        target_ids = {kitchen.id for kitchen in kitchens if safe.get(kitchen.id)}
        routes = [portal_route(owner, kitchen_id, navigation, starts=starts) for kitchen_id in target_ids]
        measured = [route for route in routes if route is not None]
        if not measured:
            graph = navigation["portal_graph"]
            reached = {(room_id, index) for room_id, index, _ in starts}
            todo = list(reached)
            while todo:
                node = todo.pop()
                for nxt in graph.get(node, ()):
                    if nxt not in reached:
                        reached.add(nxt)
                        todo.append(nxt)
            established = any(room_id in target_ids for room_id, _ in reached)
            output[opening.id] = {"reachable": established, "distance_proxy": None,
                                  "assurance": "inconclusive" if established else "unreachable"}
            continue
        best = min(measured, key=lambda route: route[0])
        output[opening.id] = {
            "reachable": True,
            "distance_proxy": best[0],
            "assurance": "shortest_path_in_modeled_clearance_graph",
            "traversed_rooms": best[1],
            "opening_ids": best[2],
            "route_geometry": best[4],
        }
    return output
