"""Routine path quality and geometric relationship preferences for V3."""

from __future__ import annotations

import heapq
from math import isfinite

from shapely.geometry import LineString, Point, Polygon, box

from ..domain import Finding, RoomType, RuleResult, freeze
from ..scoring import decreasing, weighted_mean
from ..spatial_analysis.navigation import inside_distance, portal_route, portal_reachable, portal_route_alternatives
from ..mandatory.circulation import _opening_region_starts


def _shape(room):
    return Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices])


def _inside_distance(region, start, end):
    """Compatibility name for the shared bounded in-region geodesic."""
    return inside_distance(region, start, end)


def _paths(candidate, matched, navigation):
    rooms = {room.id: room for room in candidate.rooms}
    shapes = {key: _shape(room) for key, room in rooms.items()}
    safe_regions = navigation.get("safe_regions", {}) if navigation else {}
    anchors = {key: (safe_regions[key][0].representative_point() if len(safe_regions.get(key, ())) == 1 else shape.representative_point())
               for key, shape in shapes.items()}
    if navigation:
        return rooms, shapes, anchors, {}
    ambiguous_components = {key for key, regions in safe_regions.items() if len(regions) != 1}
    graph = {key: [] for key in rooms}
    portal_graph = navigation.get("portal_graph", {}) if navigation else {}
    navigable_openings = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
    permitted_pairs = {
        tuple(sorted((left[0], right[0])))
        for left, neighbors in portal_graph.items()
        for right in neighbors
        if left[0] != right[0]
    }
    for opening in sorted(candidate.openings, key=lambda item: item.id):
        if opening.id not in matched or opening.kind.value == "window" or opening.role.value == "vehicle_access" or len(opening.rooms) != 2:
            continue
        if opening.id not in navigable_openings:
            continue
        left, right = opening.rooms
        if left not in rooms or right not in rooms:
            continue
        if left in ambiguous_components or right in ambiguous_components:
            continue
        if tuple(sorted((left, right))) not in permitted_pairs:
            continue
        centers = navigation.get("portal_centers", {}) if navigation else {}
        variants = []
        for (opening_id, a, b), (pa, pb) in centers.items():
            if opening_id != opening.id or {a[0], b[0]} != {left, right}:
                continue
            da = _inside_distance(safe_regions[a[0]][a[1]], anchors[a[0]], Point(pa))
            db = _inside_distance(safe_regions[b[0]][b[1]], anchors[b[0]], Point(pb))
            if da is not None and db is not None:
                variants.append(da + db + Point(pa).distance(Point(pb)))
        if not variants:
            continue
        cost = min(variants)
        graph[left].append((right, cost, opening.id))
        graph[right].append((left, cost, opening.id))
    return rooms, shapes, anchors, graph


def _route(source, target, graph, forbidden=(), penalties=None):
    penalties = penalties or {}
    distances = {source: (0.0, 0.0)}
    previous = {}
    queue = [(0.0, 0.0, source)]
    while queue:
        penalty, distance, room = heapq.heappop(queue)
        if (penalty, distance) != distances.get(room):
            continue
        if room == target:
            break
        for next_room, cost, opening_id in graph.get(room, ()):
            if next_room in forbidden and next_room != target:
                continue
            candidate_penalty = min(100.0, penalty + (penalties.get(next_room, 0.0) if next_room != target else 0.0))
            candidate_distance = distance + cost
            candidate = (candidate_penalty, candidate_distance)
            if candidate < distances.get(next_room, (float("inf"), float("inf"))):
                distances[next_room] = candidate
                previous[next_room] = (room, opening_id)
                heapq.heappush(queue, (candidate_penalty, candidate_distance, next_room))
    if target not in distances:
        return None
    rooms = [target]
    openings = []
    while rooms[-1] != source:
        parent, opening_id = previous[rooms[-1]]
        openings.append(opening_id)
        rooms.append(parent)
    return distances[target][1], tuple(reversed(rooms)), tuple(reversed(openings)), distances[target][0]


def _pairs(candidate, requirements, navigable=frozenset(), policy=None):
    rooms = tuple(sorted(candidate.rooms, key=lambda item: item.id))
    def of_type(kind):
        return tuple(room for room in rooms if room.type == kind)
    bedrooms, living, kitchens = of_type(RoomType.BEDROOM), of_type(RoomType.LIVING_ROOM), of_type(RoomType.KITCHEN)
    dining, veranda, baths = of_type(RoomType.DINING_ROOM), of_type(RoomType.VERANDA), of_type(RoomType.BATHROOM)
    ensuites = [
        room for room in of_type(RoomType.ATTACHED_BATHROOM)
        if any(opening.id in navigable and opening.kind.value == "door"
               and opening.role.value == "connection"
               and set(opening.rooms) == {room.id, room.attached_to}
               for opening in candidate.openings)
    ]
    route_families = []
    route_families.append(("living_to_bedroom", [(a, b) for a in living for b in bedrooms]))
    route_families.append(("bedroom_pair", [(bedrooms[i], bedrooms[j]) for i in range(len(bedrooms)) for j in range(i + 1, len(bedrooms))]))
    route_families.append(("bedroom_to_kitchen", [(a, b) for a in bedrooms for b in kitchens]))
    non_ensuite = [bed for bed in bedrooms if not any(room.attached_to == bed.id for room in ensuites)]
    route_families.append(("non_ensuite_bedroom_to_common_bath", [(a, b) for a in non_ensuite for b in baths]))
    kitchen_dining = next((item for item in getattr(policy, "route_requirements", ())
                           if item.quality_route_key == "kitchen_to_dining"), None)
    if kitchen_dining:
        if kitchen_dining.source_selection == "entrance_owner":
            source_ids = {opening.rooms[0] for opening in candidate.openings
                          if opening.role.value == kitchen_dining.source_role and opening.rooms}
            sources = [room for room in rooms if room.id in source_ids]
        elif kitchen_dining.source_selection == "required_rooms":
            source_ids = {item.id for item in requirements.rooms
                          if item.type.value in kitchen_dining.source_room_types}
            sources = [room for room in rooms if room.id in source_ids]
        else:
            sources = [room for room in rooms if room.type.value in kitchen_dining.source_room_types]
        if kitchen_dining.destination_selection == "required_rooms":
            target_ids = {item.id for item in requirements.rooms
                          if item.type.value in kitchen_dining.destination_room_types}
            targets = [room for room in rooms if room.id in target_ids]
        else:
            targets = [room for room in rooms
                       if room.type.value in kitchen_dining.destination_room_types]
    else:
        sources, targets = kitchens, dining
    shared_pairs = [(source, target) for source in sources for target in targets]
    route_families.append(("kitchen_to_dining", shared_pairs))
    route_families.append(("living_to_dining", [(a, b) for a in living for b in dining]))
    route_families.append(("veranda_to_living", [(a, b) for a in veranda for b in living]))
    route_families.append(("veranda_to_kitchen", [(a, b) for a in veranda for b in kitchens]))
    route_families.append(("living_to_common_bath", [(a, b) for a in living for b in baths]))
    return route_families


def _route_choices(family, pairs, graph, private, penalties=None, navigation=None,
                   cardinality="all", endpoint_exceptions=("source", "destination")):
    def route(source, target, forbidden):
        if navigation:
            return portal_route(source, target, navigation, forbidden, penalties)
        return _route(source, target, graph, forbidden, penalties)
    if cardinality != "any_per_source" and family != "non_ensuite_bedroom_to_common_bath":
        choices, missing = [], []
        for source, target in pairs:
            allowed = ({source.id} if "source" in endpoint_exceptions else set())
            allowed |= ({target.id} if "destination" in endpoint_exceptions else set())
            found = route(source.id, target.id, private - allowed)
            (choices if found is not None else missing).append((source, target, found) if found is not None else (source, target))
        return choices, missing
    grouped = {}
    for source, target in pairs:
        grouped.setdefault(source.id, []).append((source, target))
    choices, missing = [], []
    for _source_id, options in sorted(grouped.items()):
        reachable = []
        for source, target in options:
            allowed = ({source.id} if "source" in endpoint_exceptions else set())
            allowed |= ({target.id} if "destination" in endpoint_exceptions else set())
            found = route(source.id, target.id, private - allowed)
            if found is not None:
                reachable.append((found[3] if len(found) > 3 else 0.0,
                                  found[0], target.id, source, target, found))
        if reachable:
            _, _, _, source, target, found = min(reachable,
                key=lambda item: (item[0], item[1], item[2]))
            choices.append((source, target, found))
        else:
            missing.append((options[0][0], None))
    return choices, missing


def _ci06(candidate, requirements, policy, navigable, graph, anchors, navigation=None, shapes=None):
    config = policy.data["scoring"]["rules"]["CI-06"]
    if not config["enabled"]:
        return RuleResult("CI-06", "disabled", reason="disabled by trusted policy", applicability="disabled")
    routes, findings, samples = [], [], []
    private_types = set(policy.data["rules"]["circulation"]["private_intermediate_types"])
    private = {room.id for room in candidate.rooms if room.type.value in private_types}
    for family, pairs in _pairs(candidate, requirements, navigable, policy):
        cfg = config["routes"][family]
        family_requirement = next((item for item in getattr(policy, "route_requirements", ())
                                   if item.quality_route_key == family), None)
        route_private = private
        route_penalties = None
        cardinality = "all"
        endpoint_exceptions = ("source", "destination")
        if family_requirement:
            permitted = set(family_requirement.permitted_intermediate_types)
            prohibited = set(family_requirement.prohibited_intermediate_types)
            route_private = {room.id for room in candidate.rooms
                if room.type.value in prohibited or
                (permitted and room.type.value not in permitted)}
            route_penalties = {room.id: penalty for room in candidate.rooms
                for room_type, penalty in family_requirement.intermediate_room_penalties
                if room.type.value == room_type}
            cardinality = family_requirement.target_cardinality
            endpoint_exceptions = family_requirement.endpoint_exceptions
        preferred_detour = (family_requirement.preferred_detour
                            if family_requirement and family_requirement.preferred_detour is not None
                            else config["preferred_detour"])
        family_scores = []
        choices, missing = _route_choices(family, pairs, graph, route_private,
                                          penalties=route_penalties, navigation=navigation,
                                          cardinality=cardinality,
                                          endpoint_exceptions=endpoint_exceptions)
        for source, target in missing:
            subjects = (source.id, target.id) if target is not None else (source.id,)
            connected = target is not None and navigation and portal_reachable(source.id, target.id, navigation)
            findings.append(Finding("CI-06", "ROUTE_DISTANCE_INCONCLUSIVE" if connected else "ROUTE_UNAVAILABLE",
                                    "Clearance-aware connectivity exists, but bounded route-distance analysis was inconclusive." if connected else "No clearance-aware route through validated usable openings was established.",
                                    subjects, evidence=freeze({"reachability": "proven" if connected else "not_proven", "distance": "inconclusive" if connected else "unavailable"})))
        for source, target, found in choices:
            distance, traversed, openings, _ = found[:4]
            route_geometry = found[4] if len(found) > 4 else ()
            direct = anchors[source.id].distance(anchors[target.id])
            detour = distance / max(direct, 1e-9)
            dscore = decreasing(distance, cfg["preferred_length"], cfg["zero_length"])
            tscore = decreasing(detour, preferred_detour, config["zero_detour"])
            score = weighted_mean([(dscore, config["distance_weight"]), (tscore, config["detour_weight"])])
            family_scores.append((score, cfg["weight"]))
            alternatives = portal_route_alternatives(source.id, target.id, navigation,
                route_private - ({source.id} if "source" in endpoint_exceptions else set())
                - ({target.id} if "destination" in endpoint_exceptions else set()),
                route_penalties) if navigation else ()
            samples.append({"family": family, "source": source.id, "target": target.id,
                            "route_distance": distance, "route_distance_proxy": distance, "straight_line_reference": direct,
                            "detour_ratio_proxy": detour, "assurance": "shortest_path_in_modeled_clearance_graph" if navigation else "approximate",
                            "traversed_rooms": traversed, "opening_ids": openings,
                            "route_geometry": route_geometry,
                            "route_alternatives": tuple({"distance": route[0], "traversed_rooms": route[1],
                                                          "opening_ids": route[2], "route_geometry": route[4]}
                                                         for route in alternatives),
                            "score": score})
        expected_count = (len({source.id for source, _ in pairs})
                          if cardinality == "any_per_source" or family == "non_ensuite_bedroom_to_common_bath"
                          else len(pairs))
        if pairs and len(family_scores) != expected_count:
            continue
        if family_scores:
            routes.extend(family_scores)
    if findings:
        return RuleResult("CI-06", "blocked", tuple(findings), freeze({"routes": samples}), "one or more configured destinations have no established usable route", "applicable", None)
    if not routes:
        return RuleResult("CI-06", "not_applicable", measurements=freeze({"routes": ()}), applicability="not_applicable")
    score = weighted_mean(routes)
    assurance = "shortest_path_in_modeled_clearance_graph" if navigation else "approximate"
    return RuleResult("CI-06", "measured", measurements=freeze({"routes": samples, "assurance": assurance}), applicability="applicable", raw_score=score)


def _relationships(candidate, policy):
    rooms = tuple(sorted(candidate.rooms, key=lambda room: room.id))
    by_type = {}
    for room in rooms:
        by_type.setdefault(room.type, []).append(room)
    configs = policy.data["scoring"]["rules"]
    outputs = []
    pairs = []
    if configs["RE-01"]["enabled"]:
        for left in by_type.get(RoomType.KITCHEN, []):
            for right in by_type.get(RoomType.DINING_ROOM, []):
                pairs.append(("RE-01", left, right,
                              configs["RE-01"]["preferred_distance"],
                              configs["RE-01"]["zero_distance"]))
    communal = sorted((room for room in rooms if room.type in {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM}), key=lambda room: room.id)
    bedrooms = sorted(by_type.get(RoomType.BEDROOM, []), key=lambda room: room.id)
    for group, config_name in ((communal, "communal"), (bedrooms, "bedrooms")):
        cfg = configs["RE-02"][config_name]
        for index, left in enumerate(group):
            for right in group[index + 1:]:
                pairs.append(("RE-02", left, right, cfg["preferred_distance"], cfg["zero_distance"]))
    living = by_type.get(RoomType.LIVING_ROOM, [])
    for kind, target_rooms, table in ((RoomType.VERANDA, living, "veranda_living"),):
        cfg = configs["RE-03"][table]
        for source in by_type.get(kind, []):
            for target in target_rooms:
                pairs.append(("RE-03", source, target, cfg["preferred_distance"], cfg["zero_distance"]))
    for rule_id in ("RE-01", "RE-02", "RE-03"):
        if not configs[rule_id]["enabled"]:
            outputs.append(RuleResult(rule_id, "disabled", reason="disabled by trusted policy", applicability="disabled"))
            continue
        relevant = [pair for pair in pairs if pair[0] == rule_id]
        if rule_id == "RE-03":
            garage_scores = []
            garage_samples = []
            for garage in by_type.get(RoomType.GARAGE, []):
                alternatives = []
                for target_type, setting_name in ((RoomType.LIVING_ROOM, "garage_living"),
                                                  (RoomType.KITCHEN, "garage_kitchen"),
                                                  (RoomType.VERANDA, "garage_veranda")):
                    config = configs["RE-03"][setting_name]
                    for target in by_type.get(target_type, []):
                        distance = _shape(garage).distance(_shape(target))
                        alternatives.append((decreasing(distance, config["preferred_distance"], config["zero_distance"]), target.id, distance, setting_name))
                if alternatives:
                    best = max(alternatives, key=lambda item: (item[0], item[1]))
                    garage_scores.append((best[0], 1))
                    garage_samples.append({"garage_id": garage.id, "best_related_room_id": best[1], "relationship": best[3], "boundary_distance": best[2], "score": best[0], "unit": "project units"})
            if garage_scores:
                veranda_samples = []
                for _, a, b, preferred, zero in relevant:
                    distance = _shape(a).distance(_shape(b))
                    veranda_samples.append({"subjects": (a.id, b.id), "boundary_distance": distance,
                                            "score": decreasing(distance, preferred, zero), "unit": "project units"})
                score = weighted_mean([*garage_scores, *((item["score"], 1) for item in veranda_samples)])
                outputs.append(RuleResult(rule_id, "measured", measurements=freeze({"veranda_living_pairs": veranda_samples, "garage_best_relationships": garage_samples}), applicability="applicable", raw_score=score))
                continue
        if not relevant:
            if rule_id == "RE-03" and garage_scores:
                continue
            outputs.append(RuleResult(rule_id, "not_applicable", applicability="not_applicable", measurements=freeze({"pairs": ()})))
            continue
        samples = []
        for _, a, b, preferred, zero in relevant:
            distance = _shape(a).distance(_shape(b))
            samples.append({"subjects": (a.id, b.id), "boundary_distance": distance,
                            "score": decreasing(distance, preferred, zero), "unit": "project units"})
        score = weighted_mean([(item["score"], 1) for item in samples])
        outputs.append(RuleResult(rule_id, "measured", measurements=freeze({"pairs": samples}), applicability="applicable", raw_score=score))
    return tuple(outputs)


def _ci09_service_route(candidate, policy, matched, navigation):
    config = policy.data["scoring"]["rules"]["CI-09"]
    if not config["enabled"]:
        return RuleResult("CI-09", "disabled", reason="disabled by trusted policy", applicability="disabled")
    requirement = next((item for item in policy.route_requirements
                        if item.rule_id == "CI-09" and item.source_role == "secondary_entrance"), None)
    services = [opening for opening in candidate.openings
                if opening.id in matched and opening.role.value == "secondary_entrance"
                and len(opening.rooms) == 1]
    if not services:
        return RuleResult("CI-09", "not_applicable", applicability="not_applicable",
                          measurements=freeze({"routes": ()}))
    if requirement is None:
        return RuleResult("CI-09", "error", reason="service route requirement is missing", applicability="unknown")
    if (requirement.destination_selection == "room_types" and
            not any(room.type.value in requirement.destination_room_types for room in candidate.rooms)):
        return RuleResult("CI-09", "not_applicable", applicability="not_applicable",
                          measurements=freeze({"routes": ()}))

    service_facts = navigation.get("service_route_facts", {}) if navigation else {}
    route_rows = navigation.get("route_measurements", {}).get(requirement.requirement_id, ()) if navigation else ()
    if not route_rows and navigation:
        by_id = {room.id: room for room in candidate.rooms}
        destinations = [room for room in candidate.rooms
                        if room.type.value in requirement.destination_room_types]
        route_rows = []
        for opening in services:
            source_id = opening.rooms[0]
            if source_id not in by_id:
                continue
            starts = _opening_region_starts(opening, navigation.get("safe_regions", {}),
                float(policy.data["rules"]["circulation"]["pedestrian_footprint_width"]))
            permitted_types = set(requirement.permitted_intermediate_types)
            allowed_endpoints = {source_id} if "source" in requirement.endpoint_exceptions else set()
            rows = []
            for destination in destinations:
                endpoint_ids = allowed_endpoints | ({destination.id} if "destination" in requirement.endpoint_exceptions else set())
                forbidden = {room.id for room in candidate.rooms if room.id not in endpoint_ids and
                    (room.type.value in requirement.prohibited_intermediate_types or
                     (permitted_types and room.type.value not in permitted_types))}
                route = portal_route(source_id, destination.id, navigation, forbidden,
                    {room.id: penalty for room in candidate.rooms
                     for room_type, penalty in requirement.intermediate_room_penalties
                     if room.type.value == room_type}, starts=starts)
                rows.append({"source_opening_id": opening.id, "source_room_id": source_id,
                    "destination_room_id": destination.id, "reachable": route is not None,
                    "route_distance": route[0] if route else None,
                    "intermediate_penalty": route[3] if route else 0.0,
                    "traversed_rooms": route[1] if route else (),
                    "opening_ids": route[2] if route else (),
                    "route_geometry": route[4] if route and len(route) > 4 else (),
                    "assurance": "shortest_path_in_modeled_clearance_graph" if route else "unreachable"})
            route_rows.extend(rows)
    rows_by_opening = {}
    for row in route_rows:
        rows_by_opening.setdefault(row.get("source_opening_id"), []).append(row)
    preferred = requirement.preferred_distance or config["preferred_distance"]
    zero = config["zero_distance"]
    type_by_id = {room.id: room.type.value for room in candidate.rooms}
    measured, scores, failures = [], [], []
    blocked = []
    for opening in services:
        possible = rows_by_opening.get(opening.id, ())
        successful = [row for row in possible if row.get("reachable") and
                      row.get("assurance") == "shortest_path_in_modeled_clearance_graph" and
                      isinstance(row.get("route_distance"), (int, float)) and
                      isfinite(row["route_distance"]) and row["route_distance"] >= 0]
        if not successful:
            if any(row.get("reachable") and row.get("assurance") == "inconclusive" for row in possible):
                blocked.append(opening.id)
                continue
            failures.append(Finding("CI-09", "SERVICE_ROUTE_UNAVAILABLE",
                                    "No clearance-aware route from this service entrance to a configured kitchen was established.",
                                    (opening.id,)))
            measured.append({"opening_id": opening.id, "reachable": False, "score": 0.0})
            scores.append(0.0)
            continue
        selected = min(successful, key=lambda row: (row["route_distance"], row["destination_room_id"]))
        traversed = tuple(selected.get("traversed_rooms", ()))
        penalty_by_type = dict(requirement.intermediate_room_penalties)
        penalty = min(100.0, sum(penalty_by_type.get(type_by_id.get(room_id, ""), 0.0)
                                 for room_id in traversed[1:-1]))
        distance_score = decreasing(float(selected["route_distance"]), preferred, zero)
        score = max(0.0, distance_score - penalty)
        scores.append(score)
        measured.append({"opening_id": opening.id, "destination_room_id": selected["destination_room_id"],
                         "route_distance": selected["route_distance"], "route_assurance": selected["assurance"],
                         "intermediate_penalty": penalty, "score": score,
                         "traversed_rooms": traversed, "opening_ids": selected.get("opening_ids", ()),
                         "route_geometry": selected.get("route_geometry", ())})
    if blocked:
        return RuleResult("CI-09", "blocked", tuple(Finding("CI-09", "SERVICE_ROUTE_DISTANCE_INCONCLUSIVE",
                          "Service route connectivity is established but route distance could not be measured.", (item,))
                          for item in blocked), freeze({"routes": measured, "blocked_openings": tuple(blocked)}),
                          "one or more service routes have inconclusive distance evidence", "applicable")
    if requirement.aggregation == "worst_target":
        score = min(scores)
    else:
        score = sum(scores) / len(scores)
    return RuleResult("CI-09", "measured", tuple(failures), freeze({"routes": measured,
                      "aggregation": requirement.aggregation, "distance_preference": preferred,
                      "zero_score_distance": zero}), applicability="applicable", raw_score=score)


def _unused_hallway_branches(shape, openings):
    """Prune unused leaves from a bounded tree of rectilinear hallway cells."""
    xs = sorted({x for x, _ in shape.exterior.coords})
    ys = sorted({y for _, y in shape.exterior.coords})
    # ponytail: tree-shaped cell graphs only; cyclic or large grids need a richer partition.
    if (len(xs)-1) * (len(ys)-1) > 256:
        return None
    cells = {(i, j): box(x0, y0, x1, y1)
             for i, (x0, x1) in enumerate(zip(xs, xs[1:]))
             for j, (y0, y1) in enumerate(zip(ys, ys[1:]))
             if shape.covers(box(x0, y0, x1, y1))}
    graph = {cell: {other for other in ((cell[0]-1, cell[1]), (cell[0]+1, cell[1]),
                                       (cell[0], cell[1]-1), (cell[0], cell[1]+1)) if other in cells}
             for cell in cells}
    if not cells or sum(map(len, graph.values())) != 2 * (len(cells)-1):
        return None
    seen, todo = set(), [next(iter(cells))]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(graph[node] - seen)
    if len(seen) != len(cells):
        return None
    terminals = set()
    for opening in openings:
        line = LineString([(float(point.x), float(point.y)) for point in opening.segment])
        touched = {key for key, cell in cells.items() if cell.boundary.intersection(line).length > 1e-8}
        if not touched:
            return None
        terminals.update(touched)
    todo = [key for key, neighbors in graph.items() if len(neighbors) <= 1 and key not in terminals]
    removed = set()
    while todo:
        key = todo.pop()
        if key in removed or key in terminals:
            continue
        removed.add(key)
        for neighbor in graph[key] - removed:
            if len(graph[neighbor] - removed) <= 1 and neighbor not in terminals:
                todo.append(neighbor)
    return sum(cells[key].area for key in removed)


def evaluate(candidate, requirements, policy, *, matched=frozenset(), navigation=None):
    rule_settings = policy.data["scoring"]["rules"]
    rooms, shapes, anchors, graph = _paths(candidate, matched, navigation)
    if not rule_settings["CI-06"]["enabled"]:
        ci06 = RuleResult("CI-06", "disabled", reason="disabled by trusted policy", applicability="disabled")
    else:
        navigable = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
        ci06 = _ci06(candidate, requirements, policy, navigable, graph, anchors, navigation, shapes)
    # Hallway branch classification is limited to simple corridor shapes.
    hallways = [room for room in candidate.rooms if room.type == RoomType.HALLWAY]
    if not rule_settings["CI-07"]["enabled"]:
        ci07 = RuleResult("CI-07", "disabled", reason="disabled by trusted policy", applicability="disabled")
    elif not hallways:
        ci07 = RuleResult("CI-07", "not_applicable", applicability="not_applicable", measurements=freeze({"hallways": 0}))
    else:
        safe_regions = navigation.get("safe_regions", {}) if navigation else {}
        portal_graph = navigation.get("portal_graph", {}) if navigation else {}
        main = next((opening for opening in candidate.openings if opening.role.value == "main_entrance" and opening.id in matched and opening.rooms), None)
        blocked = []
        unserved_area = 0.0
        records = []
        total_area = sum(_shape(room).area for room in hallways)
        for hall in hallways:
            shape = _shape(hall)
            xs = {point[0] for point in shape.exterior.coords[:-1]}
            ys = {point[1] for point in shape.exterior.coords[:-1]}
            regions = safe_regions.get(hall.id, ())
            if len(regions) != 1:
                blocked.append(hall.id)
                continue
            start = (hall.id, 0)
            seen = {start}
            todo = [start]
            while todo:
                node = todo.pop()
                for nxt in portal_graph.get(node, ()):
                    if nxt not in seen:
                        seen.add(nxt)
                        if nxt[0] in rooms and rooms[nxt[0]].type == RoomType.HALLWAY:
                            todo.append(nxt)
            functional = {room_id for room_id, _ in seen if room_id in rooms and rooms[room_id].type != RoomType.HALLWAY}
            entry_connected = bool(main and main.rooms and any(node[0] == main.rooms[0] for node in seen))
            useful = len(functional) >= 2 or (entry_connected and bool(functional))
            unused = 0.0
            if not useful:
                unused = shape.area
            elif len(shape.exterior.coords) > 7:
                navigable_ids = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
                terminals = [opening for opening in candidate.openings if hall.id in opening.rooms
                             and (opening.id in navigable_ids or opening is main)]
                unused = _unused_hallway_branches(shape, terminals)
                if unused is None:
                    blocked.append(hall.id)
                    continue
            unserved_area += unused
            records.append({"hallway_id": hall.id, "area": shape.area, "unused_branch_area": unused,
                            "functional_destinations": tuple(sorted(functional)),
                            "main_entry_connected": entry_connected,
                            "classification": "useful" if useful else "unserved_dead_end"})
        if blocked:
            ci07 = RuleResult("CI-07", "blocked", measurements=freeze({"hallways": records, "unclassified_hallway_ids": tuple(sorted(blocked))}), reason="hallway branch graph is cyclic, too large, or lacks usable opening evidence", applicability="applicable")
        else:
            share = unserved_area / total_area if total_area else 0.0
            cfg = rule_settings["CI-07"]
            score = decreasing(share, cfg["preferred_unserved_share"], cfg["zero_unserved_share"])
            findings = (Finding("CI-07", "UNSERVED_HALLWAY_AREA", "A hallway region serves no route between distinct functional destinations.", tuple(item["hallway_id"] for item in records if item["classification"] == "unserved_dead_end"), freeze(share), freeze({"preferred_max": cfg["preferred_unserved_share"], "zero_at": cfg["zero_unserved_share"]}), "share"),) if share > cfg["preferred_unserved_share"] else ()
            ci07 = RuleResult("CI-07", "measured", findings, freeze({"hallways": records, "unserved_area": unserved_area, "total_hallway_area": total_area, "unserved_area_share": share, "classification": "bounded hallway cell-tree and room graph proxy"}), applicability="applicable", raw_score=score)
    # Through-traffic is scored on the configured routine route families and their
    # actual permitted room traversal. Route search minimizes room penalties first.
    penalty_cfg = policy.data["scoring"]["rules"]["CI-08"]["intermediate_room_penalties"]
    traffic = []
    type_penalties = {
        room.id: penalty_cfg.get(room.type.value, penalty_cfg["other_permitted"])
        for room in candidate.rooms
    }
    main = next((opening for opening in candidate.openings
                 if opening.role.value == "main_entrance" and opening.id in matched and opening.rooms), None)
    if main and rooms.get(main.rooms[0]) and rooms[main.rooms[0]].type == RoomType.VERANDA:
        type_penalties[main.rooms[0]] = penalty_cfg["authorized_approach_interface"]
    private_types = set(policy.data["rules"]["circulation"]["private_intermediate_types"])
    private = {room.id for room in candidate.rooms if room.type.value in private_types}
    navigable = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
    families = [(name, pairs) for name, pairs in _pairs(candidate, requirements, navigable, policy) if pairs]
    missing_routes = []
    if rule_settings["CI-08"]["enabled"]:
        for family, pairs in families:
            family_rows = []
            requirement = next((item for item in policy.route_requirements
                                if item.quality_route_key == family), None)
            family_private, family_penalties = private, type_penalties
            cardinality, endpoint_exceptions = "all", ("source", "destination")
            if requirement:
                permitted = set(requirement.permitted_intermediate_types)
                prohibited = set(requirement.prohibited_intermediate_types)
                family_private = {room.id for room in candidate.rooms
                    if room.type.value in prohibited or
                    (permitted and room.type.value not in permitted)}
                family_penalties = {room.id: penalty for room in candidate.rooms
                    for room_type, penalty in requirement.intermediate_room_penalties
                    if room.type.value == room_type}
                cardinality = requirement.target_cardinality
                endpoint_exceptions = requirement.endpoint_exceptions
            choices, missing = _route_choices(family, pairs, graph, family_private,
                family_penalties, navigation, cardinality, endpoint_exceptions)
            missing_routes.extend((family, source.id, target.id if target else None) for source, target in missing)
            for source, target, found in choices:
                distance, path, openings, penalty = found[:4]
                penalty = min(100, penalty)
                family_rows.append({"family": family, "source": source.id, "target": target.id,
                                    "traversed_rooms": path, "opening_ids": openings,
                                    "intermediate_penalty": penalty, "score": 100 - penalty,
                                    "route_distance": distance, "route_distance_proxy": distance,
                                    "route_geometry": found[4] if len(found) > 4 else (),
                                    "assurance": "shortest_path_in_modeled_clearance_graph" if navigation else "approximate"})
            traffic.extend(family_rows)
    if not rule_settings["CI-08"]["enabled"]:
        ci08 = RuleResult("CI-08", "disabled", reason="disabled by trusted policy", applicability="disabled")
    elif missing_routes:
        ci08 = RuleResult("CI-08", "blocked", measurements=freeze({"routes": traffic, "missing_routes": missing_routes}), reason="permitted route evidence is incomplete for configured through-traffic subjects", applicability="applicable")
    elif not traffic:
        ci08 = RuleResult("CI-08", "not_applicable", applicability="not_applicable", measurements=freeze({"routes": ()}))
    else:
        family_scores = [sum(row["score"] for row in traffic if row["family"] == family) /
                         (len({source.id for source, _ in pairs})
                          if family == "non_ensuite_bedroom_to_common_bath" or
                          (next((item.target_cardinality for item in policy.route_requirements
                                 if item.quality_route_key == family), "all") == "any_per_source")
                          else len(pairs))
                         for family, pairs in families]
        ci08 = RuleResult("CI-08", "measured", measurements=freeze({"routes": traffic, "family_count": len(family_scores)}), applicability="applicable", raw_score=weighted_mean([(score, 1) for score in family_scores]))
    ci09 = _ci09_service_route(candidate, policy, matched, navigation)
    return (ci06, ci07, ci08, ci09, *_relationships(candidate, policy))
