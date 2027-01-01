"""Mandatory circulation evaluation."""

from collections import deque
from dataclasses import replace
from shapely.affinity import translate
from shapely.geometry import LineString, Point
from ..domain import RoomType
from ..spatial_analysis.geometry import _grid_rectangle
from ..spatial_analysis.navigation import portal_route
from .common import _finding, _rr


def _room_nodes(room_id, safe):
    return {(room_id, index) for index in range(len(safe.get(room_id, ())))}


def _opening_region_starts(opening, safe, width):
    if not opening or len(opening.rooms) != 1:
        return ()
    owner = opening.rooms[0]
    p, q = opening.segment
    x0, y0, x1, y1 = float(p.x), float(p.y), float(q.x), float(q.y)
    line = LineString([(x0, y0), (x1, y1)])
    starts = []
    if line.length < width:
        return ()
    first, last = line.interpolate(width / 2), line.interpolate(line.length - width / 2)
    feasible = first if first.equals(last) else LineString([first, last])
    dx, dy = (width / 2, 0) if abs(x0 - x1) < 1e-8 else (0, width / 2)
    for index, region in enumerate(safe.get(owner, ())):
        for sign in (-1, 1):
            intersection = feasible.intersection(translate(region.buffer(1e-8), xoff=sign * dx, yoff=sign * dy))
            if not intersection.is_empty:
                cross = intersection.representative_point()
                starts.append((owner, index, Point(cross.x - sign * dx, cross.y - sign * dy)))
                break
    return tuple(starts)


def _owned_navigable_ensuite(candidate, room, graph, matched, safe):
    by_id = {item.id: item for item in candidate.rooms}
    for other in candidate.rooms:
        if other.type != RoomType.ATTACHED_BATHROOM or other.attached_to != room.id:
            continue
        valid_owner_door = any(
            opening.role.value == "connection" and opening.kind.value == "door"
            and opening.id in matched and set(opening.rooms) == {room.id, other.id}
            for opening in candidate.openings
        )
        if valid_owner_door and any(
            (room.id, owner_index) in graph and (other.id, bath_index) in graph[(room.id, owner_index)]
            for owner_index in range(len(safe.get(room.id, ())))
            for bath_index in range(len(safe.get(other.id, ())))
        ):
            return other
    return None


def _route_reachable(source_id, target_id, graph, rooms, requirement, source_starts=None):
    # Graph keys are (room_id, component_index); endpoints are checked by room ID.
    source_nodes = ({tuple(node[:2]) for node in source_starts}
                    if source_starts is not None else {node for node in graph if node[0] == source_id})
    targets = {node for node in graph if node[0] == target_id}
    if not source_nodes or not targets:
        return False
    by_id = {room.id: room for room in rooms}
    prohibited = set(requirement.prohibited_intermediate_types)
    permitted = set(requirement.permitted_intermediate_types)
    endpoints = {
        room_id for room_id, label in ((source_id, "source"), (target_id, "destination"))
        if label in requirement.endpoint_exceptions
    }
    seen = set(source_nodes)
    todo = list(source_nodes)
    while todo:
        node = todo.pop()
        if node in targets:
            return True
        for neighbor in graph.get(node, ()):
            room_id = neighbor[0]
            room_type = by_id[room_id].type.value
            if room_id not in endpoints and (room_type in prohibited or (permitted and room_type not in permitted)):
                continue
            if neighbor not in seen:
                seen.add(neighbor)
                todo.append(neighbor)
    return False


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
    starts = _opening_region_starts(main, safe, 2 * half_width) if main else ()
    if main:
        p, q = main.segment
        line = LineString([(float(p.x), float(p.y)), (float(q.x), float(q.y))])
        if abs(line.length - 2 * half_width) <= tolerance:
            uncertain_geometry = True
    entrance_blocked = entrance_ambiguous or not starts
    navigation_facts = {"safe_regions": safe, "portal_graph": graph,
                        "entrance_nodes": frozenset(tuple(node[:2]) for node in starts),
                        "entrance_starts": frozenset(starts),
                        "navigable_openings": frozenset(navigable_openings),
                        "portal_edges": portal_edges, "portal_centers": portal_centers}
    by_id = {room.id: room for room in candidate.rooms}
    main_candidates = [opening for opening in candidate.openings
                       if opening.role.value == "main_entrance"]
    route_results = {rule_id: [] for rule_id in ("CI-01", "CI-02", "CI-03", "CI-04", "CI-09")}
    route_measurements = {}
    service_route_facts = {}

    for requirement in policy.route_requirements:
        if requirement.source_selection == "entrance_owner":
            entrances = [opening for opening in candidate.openings
                         if opening.role.value == requirement.source_role
                         and opening.id in matched and len(opening.rooms) == 1]
            if requirement.source_role == "main_entrance" and len(main_candidates) != 1:
                route_results[requirement.rule_id].append(
                    ("blocked", (), "main entrance designation is missing or ambiguous", requirement.requirement_id))
                continue
            sources = [(by_id[opening.rooms[0]], opening) for opening in entrances
                       if opening.rooms[0] in by_id]
            if requirement.source_role == "main_entrance" and not sources:
                route_results[requirement.rule_id].append(
                    ("blocked", (), "main entrance owner has no usable opening region", requirement.requirement_id))
                continue
        else:
            sources = [(room, None) for room in candidate.rooms
                       if room.type.value in requirement.source_room_types]

        if requirement.destination_selection == "required_rooms":
            destinations = [by_id[item.id] for item in req.rooms
                            if item.type.value in requirement.destination_room_types and item.id in by_id]
        else:
            destinations = [room for room in candidate.rooms
                            if room.type.value in requirement.destination_room_types]

        if requirement.source_role == "main_entrance" and requirement.rule_id == "CI-02":
            destinations = [room for room in destinations if not sources or room.id != sources[0][0].id]

        if not sources or not destinations:
            if requirement.applicability == "always" or (
                    sources and requirement.missing_target_behavior != "not_applicable"):
                status = "fail" if requirement.missing_target_behavior == "fail" else "blocked"
                if requirement.rule_id == "CI-03" and not destinations:
                    code, message = "NO_COMMON_BATHROOM", "No common bathroom is available."
                else:
                    code, message = "ROUTE_TARGET_MISSING", "A required route source or destination target is missing."
                finding = _finding(requirement.rule_id, code, message,
                                   tuple(room.id for room, _ in sources))
                route_results[requirement.rule_id].append((status, (finding,), message, requirement.requirement_id))
            else:
                route_results[requirement.rule_id].append(
                    ("not_applicable", (), None, requirement.requirement_id))
            continue

        if requirement.conditional_exemption == "owned_navigable_ensuite":
            sources = [(room, opening) for room, opening in sources
                       if _owned_navigable_ensuite(candidate, room, graph, matched, safe) is None]
            if not sources:
                route_results[requirement.rule_id].append(
                    ("not_applicable", (), None, requirement.requirement_id))
                continue

        route_rows = []
        failures = []
        inconclusive = False
        for source, source_opening in sources:
            source_starts = (starts if source_opening and source_opening.role.value == "main_entrance"
                             else _opening_region_starts(source_opening, safe, 2 * half_width)
                             if source_opening else ())
            target_rows = []
            for destination in destinations:
                reachable_route = _route_reachable(source.id, destination.id, graph,
                                                   candidate.rooms, requirement,
                                                   source_starts if source_opening else None)
                row = {"destination_room_id": destination.id,
                       "reachable": reachable_route,
                       "route_distance": None,
                       "assurance": "unreachable"}
                if reachable_route:
                    allowed_endpoints = {
                        room_id for room_id, label in ((source.id, "source"),
                                                       (destination.id, "destination"))
                        if label in requirement.endpoint_exceptions
                    }
                    permitted_types = set(requirement.permitted_intermediate_types)
                    forbidden_rooms = {
                        room.id for room in candidate.rooms
                        if room.id not in allowed_endpoints
                        and (room.type.value in requirement.prohibited_intermediate_types
                             or (permitted_types and room.type.value not in permitted_types))
                    }
                    measure_distance = (requirement.max_distance is not None
                                        or requirement.rule_id == "CI-09"
                                        or requirement.quality_route_key is not None)
                    if not measure_distance:
                        row["assurance"] = "reachability_only"
                    else:
                        route = portal_route(
                            source.id, destination.id, navigation_facts,
                            forbidden=forbidden_rooms,
                            penalties=dict(requirement.intermediate_room_penalties),
                            starts=source_starts,
                        )
                        if route is None:
                            row["assurance"] = "inconclusive"
                            inconclusive |= (requirement.max_distance is not None
                                             or requirement.rule_id == "CI-09")
                        else:
                            distance, traversed, opening_ids, penalty = route[:4]
                            row.update({
                                "route_distance": distance,
                                "intermediate_penalty": penalty,
                                "assurance": "shortest_path_in_modeled_clearance_graph",
                                "traversed_rooms": traversed,
                                "opening_ids": opening_ids,
                                "route_geometry": route[4] if len(route) > 4 else (),
                                "within_maximum_distance": (
                                    requirement.max_distance is None or distance <= requirement.max_distance
                                ),
                            })
                target_rows.append(row)
            if source_opening and source_opening.role.value == "secondary_entrance":
                service_choices = [row for row in target_rows
                                   if row["reachable"] and row["route_distance"] is not None]
                if service_choices:
                    best = min(service_choices, key=lambda row: (
                        row.get("intermediate_penalty", 0.0), row["route_distance"],
                        row["destination_room_id"]))
                    service_route_facts[source_opening.id] = {
                        "reachable": True, "distance_proxy": best["route_distance"],
                        "intermediate_penalty": best.get("intermediate_penalty", 0.0),
                        "assurance": best["assurance"],
                        "traversed_rooms": best.get("traversed_rooms", ()),
                        "opening_ids": best.get("opening_ids", ()),
                        "route_geometry": best.get("route_geometry", ()),
                        "destination_room_id": best["destination_room_id"],
                    }
            route_rows.extend({
                "requirement_id": requirement.requirement_id,
                "source_room_id": source.id,
                "source_opening_id": source_opening.id if source_opening else None,
                **row,
            } for row in target_rows)
            if not safe.get(source.id):
                failures.append(_finding(requirement.rule_id, "NO_WALKABLE_PRIMARY_REGION",
                                         "The required source room has no modeled walkable region.", (source.id,)))
            for row in target_rows:
                if not safe.get(row["destination_room_id"]):
                    failures.append(_finding(requirement.rule_id, "NO_WALKABLE_PRIMARY_REGION",
                                             "The required destination has no modeled walkable region.",
                                             (source.id, row["destination_room_id"])))
            if requirement.target_cardinality == "all":
                bad = [row for row in target_rows
                       if not row["reachable"] or not row.get("within_maximum_distance", True)]
            else:
                bad = [] if any(row["reachable"] and row.get("within_maximum_distance", True)
                                for row in target_rows) else target_rows
            if bad:
                code = {
                    "CI-01": "REQUIRED_ROOM_UNREACHABLE",
                    "CI-02": "NO_PRIVACY_COMPLIANT_COMMUNAL_ROUTE",
                    "CI-03": "COMMON_BATH_UNREACHABLE",
                    "CI-04": "KITCHEN_DINING_UNREACHABLE",
                    "CI-09": "SERVICE_ROUTE_UNAVAILABLE",
                }[requirement.rule_id]
                failed_targets = tuple(row["destination_room_id"] for row in bad)
                failures.append(_finding(
                    requirement.rule_id, code,
                    "No route satisfying the configured reachability and distance conditions was established.",
                    (source.id, *failed_targets),
                ))
        route_measurements[requirement.requirement_id] = tuple(route_rows)
        if inconclusive and not failures:
            route_results[requirement.rule_id].append(
                ("blocked", (), "connected routes have inconclusive distance analysis", requirement.requirement_id))
        else:
            route_results[requirement.rule_id].append(
                ("fail" if failures else "pass", tuple(failures), None, requirement.requirement_id))

    results = []
    for rule_id in ("CI-01", "CI-02", "CI-03", "CI-04", "CI-09"):
        items = route_results[rule_id]
        findings = tuple(finding for _, rows, _, _ in items for finding in rows)
        statuses = [status for status, _, _, _ in items]
        if any(status == "blocked" for status in statuses):
            status = "blocked"
            reason = next(reason for item_status, _, reason, _ in items if item_status == "blocked")
        elif any(status == "fail" for status in statuses):
            status, reason = "fail", None
        elif statuses and all(item == "not_applicable" for item in statuses):
            status, reason = "not_applicable", None
        else:
            status, reason = "pass", None
        results.append(_rr(
            rule_id, findings, status=status, reason=reason,
            measurements={"requirements": tuple(
                {"requirement_id": requirement_id, "status": item_status}
                for item_status, _, _, requirement_id in items
            ), "routes": tuple(row for requirement_id, rows in route_measurements.items()
                               if any(item[3] == requirement_id for item in items)
                               for row in rows)},
        ))
    navigation_facts["route_measurements"] = route_measurements
    navigation_facts["service_route_facts"] = service_route_facts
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
        return results, navigation_facts
    return results


def _service_route_facts(candidate, matched, navigation, policy):
    """Return route facts already measured by the typed circulation requirements."""
    if "service_route_facts" in navigation:
        return navigation["service_route_facts"]
    # Legacy fallback for callers constructing navigation facts directly.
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
