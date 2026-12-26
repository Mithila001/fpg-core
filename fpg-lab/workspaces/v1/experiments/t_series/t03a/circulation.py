"""Deterministic potential-connection routing and hallway traffic."""

from heapq import heappop, heappush
from math import ceil, hypot
from typing import Any

from shapely.geometry import Point

from .spatial import lower_score


class Graph:
    def __init__(self, spec, rooms, connections, allowed_pairs, settings):
        self.rooms = {r.room_id: r for r in rooms}
        self.room_order = {r.room_id: index for index, r in enumerate(rooms)}
        self.connections = connections
        self.route_cache = {}
        self.edges: dict[tuple[str, int], dict[tuple[str, int], tuple[float, float]]] = {}
        self.positions: dict[tuple[str, int], tuple[float, float]] = {}
        self.hall_access: dict[tuple[str, str], tuple[float, float]] = {}
        self.assigned = {}
        self.transit = settings["circulation"]["transit"]
        for relation in spec.room_relations:
            source = str(relation.source_room_id)
            if source in self.rooms and self.rooms[source].room_type == "attached_bathroom":
                self.assigned[source] = {str(target) for target in relation.target_room_ids}
        for room in rooms:
            if room.room_type == "hallway":
                axis = room.axis
                count = max(1, ceil(axis.length / settings["circulation"]["hallway_spacing"]))
                for i in range(count + 1):
                    p = axis.interpolate(i/count, normalized=True) if axis.length else axis
                    self.node((room.room_id, i), (max(0, min(spec.floor.width, p.x)),
                                                 max(0, min(spec.floor.length, p.y))))
            else:
                self.node((room.room_id, 0), (room.x, room.y))
        allowed = {frozenset(pair) for pair in allowed_pairs}
        for index, a in enumerate(rooms):
            for b in rooms[index+1:]:
                if frozenset((a.room_type, b.room_type)) not in allowed:
                    continue
                if a.room_type == "attached_bathroom" and b.room_id not in self.assigned.get(a.room_id, set()):
                    continue
                if b.room_type == "attached_bathroom" and a.room_id not in self.assigned.get(b.room_id, set()):
                    continue
                connection = connections.get(a.room_id, b.room_id)
                limits = connections.settings
                if connection["gap"] > limits["maximum_gap"] or connection["obstruction"] > limits["maximum_obstruction"]:
                    continue
                points = dict(zip(connection["rooms"], connection["points"], strict=True))
                endpoints = []
                access = []
                for room in (a, b):
                    target = points[room.room_id]
                    if room.room_type == "hallway":
                        position = room.axis.interpolate(room.axis.project(Point(target)))
                        location = (max(0, min(spec.floor.width, position.x)),
                                    max(0, min(spec.floor.length, position.y)))
                        self.hall_access[(room.room_id, (b if room is a else a).room_id)] = location
                        node = (room.room_id, len([n for n in self.edges if n[0] == room.room_id]))
                        self.node(node, location)
                    else:
                        node = (room.room_id, 0)
                    endpoints.append(node)
                    position = self.positions[node]
                    access.append(hypot(position[0]-target[0], position[1]-target[1]))
                self.edge(endpoints[0], endpoints[1], connection["score"], distance=sum(access) + connection["gap"])
        for room in rooms:
            if room.room_type == "hallway":
                nodes = sorted((n for n in self.edges if n[0] == room.room_id),
                               key=lambda n: room.axis.project(Point(self.positions[n])))
                for a, b in zip(nodes, nodes[1:], strict=False):
                    self.edge(a, b, 100)

    def node(self, node, position):
        self.edges[node] = {}
        self.positions[node] = position

    def edge(self, a, b, quality, distance=None):
        p, q = self.positions[a], self.positions[b]
        if distance is None:
            distance = hypot(p[0]-q[0], p[1]-q[1])
        self.edges[a][b] = (distance, quality)
        self.edges[b][a] = (distance, quality)

    def route(self, source, target, traffic):
        key = source, target, traffic
        if key in self.route_cache:
            return self.route_cache[key]
        starts = [n for n in self.edges if n[0] == source]
        queue: list = []
        best: dict = {}
        previous: dict = {}
        for node in starts:
            best[node] = (0, -100)
            heappush(queue, (0, -100, self.room_order[node[0]], node[1], node))
        goal = None
        while queue:
            distance, negative_quality, _, _, node = heappop(queue)
            if best[node] != (distance, negative_quality):
                continue
            if node[0] == target:
                goal = node
                break
            room = self.rooms[node[0]]
            if node[0] != source:
                allowed = room.room_type in self.transit["always"]
                allowed |= room.room_type in self.transit.get(traffic, [])
                allowed |= room.room_type == "veranda" and (self.rooms[source].room_type == "veranda" or self.rooms[target].room_type == "veranda")
                allowed |= (room.room_type == "bedroom" and
                            (room.room_id in self.assigned.get(source, set())
                             or room.room_id in self.assigned.get(target, set())))
                if not allowed:
                    continue
            for nxt, (step, quality) in self.edges[node].items():
                cost = (distance+step, -min(-negative_quality, quality))
                if nxt not in best or cost < best[nxt]:
                    best[nxt], previous[nxt] = cost, node
                    heappush(queue, (*cost, self.room_order[nxt[0]], nxt[1], nxt))
        if goal is None:
            self.route_cache[key] = None
            return None
        path = [goal]
        while path[-1] in previous:
            path.append(previous[path[-1]])
        path.reverse()
        quality = min((self.edges[a][b][1] for a, b in zip(path, path[1:], strict=False)), default=100)
        result = {"distance": best[goal][0], "quality": quality, "nodes": path,
                  "rooms": list(dict.fromkeys(node[0] for node in path))}
        self.route_cache[key] = result
        return result

    def direct(self, a, b):
        return any(other[0] == b for node, edges in self.edges.items() if node[0] == a for other in edges)

    def direct_quality(self, a, b):
        return max((quality for node, edges in self.edges.items() if node[0] == a
                    for other, (_, quality) in edges.items() if other[0] == b), default=0)


def evaluate(spec, rooms, connections, allowed_pairs, settings):
    graph = Graph(spec, rooms, connections, allowed_pairs, settings)
    config = settings["circulation"]
    by_type: dict[str, list[Any]] = {}
    for room in rooms:
        by_type.setdefault(room.room_type, []).append(room)
    routes = []
    for source_type, target_type, traffic, preferred, zero, importance in config["routes"]:
        sources, targets = by_type.get(source_type, []), by_type.get(target_type, [])
        pairs = []
        if source_type == "bedroom" and target_type == "bathroom":
            for source in sources:
                choices = [(graph.route(source.room_id, target.room_id, traffic), target) for target in targets]
                reachable = [(path, target) for path, target in choices if path is not None]
                pairs.append((source, min(reachable, key=lambda row: row[0]["distance"])[1] if reachable else (targets[0] if targets else None)))
        elif target_type == "attached_bathroom":
            for target in targets:
                source = next((r for r in sources if r.room_id in graph.assigned.get(target.room_id, set())), None)
                if source:
                    pairs.append((source, target))
        elif source_type == "bedroom":
            pairs = [(source, targets[0] if targets else None) for source in sources]
        elif target_type in ("bedroom", "bathroom"):
            pairs = [(sources[0], target) for target in targets] if sources else []
        elif sources and targets:
            pairs = [(sources[0], targets[0])]
        pairs = [(s, t) for s, t in pairs if t is not None]
        for source, target in pairs:
            assert target is not None
            path = graph.route(source.room_id, target.room_id, traffic)
            direct = hypot(source.x-target.x, source.y-target.y)
            if path is None:
                score = 0
            else:
                ratio = path["distance"] / direct if direct > 1e-6 else (1 if path["distance"] < 1e-6 else config["detour_zero"])
                score = (config["distance_weight"]*lower_score(path["distance"], preferred, zero)
                         + config["detour_weight"]*lower_score(ratio, config["detour_preferred"], config["detour_zero"]))
                score /= config["distance_weight"] + config["detour_weight"]
            routes.append({"source": source.room_id, "target": target.room_id, "traffic": traffic,
                           "importance": importance/len(pairs), "score": score, "path": path})
    functional = (sum(r["score"]*r["importance"] for r in routes)/sum(r["importance"] for r in routes)) if routes else None
    living = by_type.get("living_room", [None])[0]
    halls = by_type.get("hallway", [])
    access = []
    if living:
        for room in rooms:
            if room.room_id != living.room_id and room.room_type != "hallway":
                path = graph.route(living.room_id, room.room_id, "public")
                access.append(path["quality"] if path else 0)
    anchored = []
    for hall in halls:
        scores = [graph.direct_quality(hall.room_id, living.room_id)] if living else [0]
        scores += [min(graph.direct_quality(hall.room_id, other.room_id),
                       graph.direct_quality(other.room_id, living.room_id))
                   for other in halls if other is not hall] if living else []
        anchored.append(max(scores))
    service = []
    for room in by_type.get("kitchen", []) + by_type.get("dining_room", []):
        scores = [graph.direct_quality(room.room_id, living.room_id)] if living else [0]
        scores += [min(graph.direct_quality(room.room_id, hall.room_id),
                       graph.direct_quality(hall.room_id, living.room_id))
                   for hall in halls] if living else []
        service.append(max(scores))
    dining, kitchens = by_type.get("dining_room", []), by_type.get("kitchen", [])
    kitchen_dining = None
    if dining and kitchens:
        d, k = dining[0], kitchens[0]
        scores = [graph.direct_quality(d.room_id, k.room_id)]
        for hall in halls:
            dnodes = [n for n in graph.edges if n[0] == hall.room_id and any(x[0] == d.room_id for x in graph.edges[n])]
            knodes = [n for n in graph.edges if n[0] == hall.room_id and any(x[0] == k.room_id for x in graph.edges[n])]
            for a in dnodes:
                for b in knodes:
                    dining_access = graph.hall_access[(hall.room_id, d.room_id)]
                    kitchen_access = graph.hall_access[(hall.room_id, k.room_id)]
                    segment = abs(hall.axis.project(Point(dining_access)) - hall.axis.project(Point(kitchen_access)))
                    if segment <= config["kitchen_dining_limit"]:
                        da = max(q for n, (_, q) in graph.edges[a].items() if n[0] == d.room_id)
                        kb = max(q for n, (_, q) in graph.edges[b].items() if n[0] == k.room_id)
                        scores.append(min(da, kb))
        kitchen_dining = max(scores)
    def mean(values):
        return sum(values) / len(values) if values else None
    components = list(zip((mean(access), mean(anchored), mean(service), kitchen_dining),
                          config["critical_weights"], strict=True))
    valid = [(score, weight) for score, weight in components if score is not None and weight > 0]
    critical = sum(s*w for s, w in valid)/sum(w for _, w in valid) if valid else None
    traffic_score, traffic_detail = traffic_quality(halls, by_type, routes, settings)
    return critical, functional, traffic_score, {"routes": routes, "critical": components, "traffic": traffic_detail}


def traffic_quality(halls, by_type, routes, settings):
    if not halls:
        return None, {}
    usage: dict[str, dict[str, Any]] = {hall.room_id: {"public": 0., "private": 0.} for hall in halls}
    for route in routes:
        if route["path"]:
            for room_id in set(route["path"]["rooms"]) & usage.keys():
                usage[room_id][route["traffic"]] += route["importance"]
    total = sum(sum(v.values()) for v in usage.values())
    rules = settings["traffic"]
    mult = rules["single_hall_multiplier"] if len(halls) == 1 else rules["multiple_hall_multiplier"]
    separation = (sum(100 * (1 - mult * 2 * min(v["public"], v["private"]) / sum(v.values()))
                      * sum(v.values()) for v in usage.values() if sum(v.values())) / total
                  if total else None)
    utilization = 100*sum(bool(sum(v.values())) for v in usage.values())/len(halls)
    living = by_type["living_room"][0].nominal_area
    balance = lower_score(sum(h.nominal_area for h in halls)/living, rules["area_preferred"], rules["area_zero"])
    parts = [(separation, rules["separation_weight"]), (utilization, rules["utilization_weight"]),
             (balance, rules["area_weight"])]
    active = [(s, w) for s, w in parts if s is not None and w > 0]
    for values in usage.values():
        values["classification"] = ("mixed" if values["public"] and values["private"] else
                                    "public" if values["public"] else "private" if values["private"] else "unused")
    return (sum(s*w for s, w in active)/sum(w for _, w in active) if active else None), usage
