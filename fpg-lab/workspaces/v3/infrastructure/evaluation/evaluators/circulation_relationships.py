"""Routine path quality and geometric relationship preferences for V3."""

from __future__ import annotations

import heapq

from shapely.geometry import LineString, Polygon

from ..domain import Finding, RoomType, RuleResult, freeze
from ..scoring import decreasing, weighted_mean


def _shape(room):
    return Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices])


def _paths(candidate, matched, navigation):
    rooms = {room.id: room for room in candidate.rooms}
    shapes = {key: _shape(room) for key, room in rooms.items()}
    safe_regions = navigation.get("safe_regions", {}) if navigation else {}
    anchors = {key: (safe_regions[key][0].representative_point() if len(safe_regions.get(key, ())) == 1 else shape.representative_point())
               for key, shape in shapes.items()}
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
        portal = LineString([(float(p.x), float(p.y)) for p in opening.segment]).interpolate(0.5, normalized=True)
        # Distances through each room are straight-line lower-bound proxies. Route existence
        # still requires the validated actual portal graph; score records approximate assurance.
        cost = anchors[left].distance(portal) + anchors[right].distance(portal)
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


def _pairs(candidate, requirements, navigable=frozenset()):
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
    route_families.append(("kitchen_to_dining", [(a, b) for a in kitchens for b in dining]))
    route_families.append(("living_to_dining", [(a, b) for a in living for b in dining]))
    route_families.append(("veranda_to_living", [(a, b) for a in veranda for b in living]))
    route_families.append(("veranda_to_kitchen", [(a, b) for a in veranda for b in kitchens]))
    route_families.append(("living_to_common_bath", [(a, b) for a in living for b in baths]))
    return route_families


def _route_choices(family, pairs, graph, private, penalties=None):
    if family != "non_ensuite_bedroom_to_common_bath":
        choices, missing = [], []
        for source, target in pairs:
            found = _route(source.id, target.id, graph, private - {source.id, target.id}, penalties)
            (choices if found is not None else missing).append((source, target, found) if found is not None else (source, target))
        return choices, missing
    grouped = {}
    for source, target in pairs:
        grouped.setdefault(source.id, []).append((source, target))
    choices, missing = [], []
    for _source_id, options in sorted(grouped.items()):
        reachable = []
        for source, target in options:
            found = _route(source.id, target.id, graph, private - {source.id, target.id}, penalties)
            if found is not None:
                reachable.append((found[0], target.id, source, target, found))
        if reachable:
            _, _, source, target, found = min(reachable, key=lambda item: (item[0], item[1]))
            choices.append((source, target, found))
        else:
            missing.append((options[0][0], None))
    return choices, missing


def _ci06(candidate, requirements, policy, navigable, graph, anchors):
    config = policy.data["scoring"]["rules"]["CI-06"]
    if not config["enabled"]:
        return RuleResult("CI-06", "disabled", reason="disabled by trusted policy", applicability="disabled")
    routes, findings, samples = [], [], []
    private = {room.id for room in candidate.rooms if room.type in {RoomType.BEDROOM, RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM}}
    for family, pairs in _pairs(candidate, requirements, navigable):
        cfg = config["routes"][family]
        family_scores = []
        choices, missing = _route_choices(family, pairs, graph, private)
        for source, target in missing:
            subjects = (source.id, target.id) if target is not None else (source.id,)
            findings.append(Finding("CI-06", "ROUTE_UNAVAILABLE", "No route through validated usable openings was established.", subjects, evidence=freeze({"assurance": "unavailable"})))
        for source, target, found in choices:
            distance, traversed, openings, _ = found
            # Direct polygon distance is a valid geometric lower bound; route length is a
            # feasible graph proxy, not an exact clearance-aware shortest path.
            direct = anchors[source.id].distance(anchors[target.id])
            detour = distance / max(direct, 1e-9)
            dscore = decreasing(distance, cfg["preferred_length"], cfg["zero_length"])
            tscore = decreasing(detour, config["preferred_detour"], config["zero_detour"])
            score = weighted_mean([(dscore, config["distance_weight"]), (tscore, config["detour_weight"])])
            family_scores.append((score, cfg["weight"]))
            samples.append({"family": family, "source": source.id, "target": target.id,
                            "route_distance_proxy": distance, "straight_line_reference": direct,
                            "detour_ratio_proxy": detour, "assurance": "approximate",
                            "traversed_rooms": traversed, "opening_ids": openings, "score": score})
        if pairs and len(family_scores) != (len(pairs) if family != "non_ensuite_bedroom_to_common_bath" else len({source.id for source, _ in pairs})):
            continue
        if family_scores:
            routes.extend(family_scores)
    if findings:
        return RuleResult("CI-06", "blocked", tuple(findings), freeze({"routes": samples}), "one or more configured destinations have no established usable route", "applicable", None)
    if not routes:
        return RuleResult("CI-06", "not_applicable", measurements=freeze({"routes": ()}), applicability="not_applicable")
    score = weighted_mean(routes)
    return RuleResult("CI-06", "measured", measurements=freeze({"routes": samples, "assurance": "approximate"}), applicability="applicable", raw_score=score)


def _relationships(candidate, policy):
    rooms = tuple(sorted(candidate.rooms, key=lambda room: room.id))
    by_type = {}
    for room in rooms:
        by_type.setdefault(room.type, []).append(room)
    configs = policy.data["scoring"]["rules"]
    outputs = []
    pairs = []
    for left in by_type.get(RoomType.KITCHEN, []):
        for right in by_type.get(RoomType.DINING_ROOM, []):
            pairs.append(("RE-01", left, right, configs["RE-01"]["preferred_distance"], configs["RE-01"]["zero_distance"]))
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


def evaluate(candidate, requirements, policy, *, matched=frozenset(), navigation=None):
    rule_settings = policy.data["scoring"]["rules"]
    rooms, shapes, anchors, graph = _paths(candidate, matched, navigation)
    if not rule_settings["CI-06"]["enabled"]:
        ci06 = RuleResult("CI-06", "disabled", reason="disabled by trusted policy", applicability="disabled")
    else:
        navigable = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
        ci06 = _ci06(candidate, requirements, policy, navigable, graph, anchors)
    # A conservative blockage is explicit until complete free-space branch classification exists.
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
            # ponytail: classify whole simple hallway rooms at room-graph resolution; upgrade to geometric branch partitioning when that analysis exists.
            if len(xs) != 2 or len(ys) != 2 or len(regions) != 1:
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
                        todo.append(nxt)
            functional = {room_id for room_id, _ in seen if room_id in rooms and rooms[room_id].type != RoomType.HALLWAY}
            entry_connected = bool(main and main.rooms and any(node[0] == main.rooms[0] for node in seen))
            useful = len(functional) >= 2 or (entry_connected and bool(functional))
            if not useful:
                unserved_area += shape.area
            records.append({"hallway_id": hall.id, "area": shape.area,
                            "functional_destinations": tuple(sorted(functional)),
                            "main_entry_connected": entry_connected,
                            "classification": "useful" if useful else "unserved_dead_end"})
        if blocked:
            ci07 = RuleResult("CI-07", "blocked", measurements=freeze({"hallways": records, "unclassified_hallway_ids": tuple(sorted(blocked))}), reason="branch usefulness is only classified for one-component rectangular hallway regions", applicability="applicable")
        else:
            share = unserved_area / total_area if total_area else 0.0
            cfg = rule_settings["CI-07"]
            score = decreasing(share, cfg["preferred_unserved_share"], cfg["zero_unserved_share"])
            findings = (Finding("CI-07", "UNSERVED_HALLWAY_AREA", "A simple hallway region serves no route between distinct functional destinations.", tuple(item["hallway_id"] for item in records if item["classification"] == "unserved_dead_end"), freeze(share), freeze({"preferred_max": cfg["preferred_unserved_share"], "zero_at": cfg["zero_unserved_share"]}), "share"),) if share > cfg["preferred_unserved_share"] else ()
            ci07 = RuleResult("CI-07", "measured", findings, freeze({"hallways": records, "unserved_area": unserved_area, "total_hallway_area": total_area, "unserved_area_share": share, "classification": "simple hallway room graph proxy"}), applicability="applicable", raw_score=score)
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
    private = {room.id for room in candidate.rooms if room.type in {RoomType.BEDROOM, RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM}}
    navigable = navigation.get("navigable_openings", frozenset()) if navigation else frozenset()
    families = [(name, pairs) for name, pairs in _pairs(candidate, requirements, navigable) if pairs]
    missing_routes = []
    if rule_settings["CI-08"]["enabled"]:
        for family, pairs in families:
            family_rows = []
            choices, missing = _route_choices(family, pairs, graph, private, type_penalties)
            missing_routes.extend((family, source.id, target.id if target else None) for source, target in missing)
            for source, target, found in choices:
                distance, path, openings, penalty = found
                penalty = min(100, penalty)
                family_rows.append({"family": family, "source": source.id, "target": target.id,
                                    "traversed_rooms": path, "opening_ids": openings,
                                    "intermediate_penalty": penalty, "score": 100 - penalty,
                                    "route_distance_proxy": distance, "assurance": "approximate"})
            traffic.extend(family_rows)
    if not rule_settings["CI-08"]["enabled"]:
        ci08 = RuleResult("CI-08", "disabled", reason="disabled by trusted policy", applicability="disabled")
    elif missing_routes:
        ci08 = RuleResult("CI-08", "blocked", measurements=freeze({"routes": traffic, "missing_routes": missing_routes}), reason="permitted route evidence is incomplete for configured through-traffic subjects", applicability="applicable")
    elif not traffic:
        ci08 = RuleResult("CI-08", "not_applicable", applicability="not_applicable", measurements=freeze({"routes": ()}))
    else:
        family_scores = [sum(row["score"] for row in traffic if row["family"] == family) / (len({source.id for source, _ in pairs}) if family == "non_ensuite_bedroom_to_common_bath" else len(pairs))
                         for family, pairs in families]
        ci08 = RuleResult("CI-08", "measured", measurements=freeze({"routes": traffic, "family_count": len(family_scores)}), applicability="applicable", raw_score=weighted_mean([(score, 1) for score in family_scores]))
    return (ci06, ci07, ci08, *_relationships(candidate, policy))
