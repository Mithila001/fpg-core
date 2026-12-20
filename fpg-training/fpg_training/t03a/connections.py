"""Potential shared-wall connections between approximate footprints."""

from shapely.geometry import LineString, Point
from shapely.ops import nearest_points, unary_union

from .spatial import lower_score


class Connections:
    def __init__(self, rooms, settings, entrance_width, width=10):
        self.rooms = {room.room_id: room for room in rooms}
        self.settings = settings["connection"]
        self.adjacency_weights = settings["adjacency_weights"]
        self.entrance_width = entrance_width
        self.width = width
        self.cache = {}

    def get(self, first, second):
        key = tuple(sorted((first, second)))
        if key in self.cache:
            return self.cache[key]
        a, b = (self.rooms[room_id] for room_id in key)
        gap = max(0, a.axis.distance(b.axis) - a.radius - b.radius)
        width = self.entrance_width if {a.room_type, b.room_type} == {"veranda", "living_room"} else self.width
        p, q = nearest_points(a.shape, b.shape)
        if p.distance(q) < 1e-6:
            mid = a.shape.intersection(b.shape).centroid
            if mid.is_empty:
                mid = Point((a.x+b.x)/2, (a.y+b.y)/2)
            corridor = mid.buffer(width / 2, cap_style="square")
        else:
            corridor = LineString((p, q)).buffer(width / 2, cap_style="flat")
        corridor = corridor.difference(unary_union([a.shape, b.shape]))
        others = [r.shape for r in self.rooms.values() if r.room_id not in key]
        obstacles = unary_union(others)
        obstruction = min(1.0, corridor.intersection(obstacles).area / corridor.area) if corridor.area else 0
        score = lower_score(gap, self.settings["preferred_gap"], self.settings["zero_gap"]) * (1-obstruction)
        result = {"gap": gap, "obstruction": obstruction, "score": score,
                  "points": ((p.x, p.y), (q.x, q.y)), "rooms": key}
        self.cache[key] = result
        return result


def adjacency(spec, rooms, connections):
    by_id = {room.room_id: room for room in rooms}
    families: dict[str, list[float]] = {"entrance": [], "bedroom": [], "bathroom": [], "attached_bathroom": [],
                                       "kitchen_dining": [], "hallway": []}
    findings = []
    for relation in spec.room_relations:
        if relation.strength.value != "hard" or str(relation.source_room_id) not in by_id:
            continue
        source = by_id[str(relation.source_room_id)]
        targets = [str(target) for target in relation.target_room_ids if str(target) in by_id]
        scores = [connections.get(source.room_id, target)["score"] for target in targets]
        score = (min(scores) if relation.match_policy.value == "and" else max(scores)) if scores else 0
        family = {"veranda": "entrance", "garage": "entrance"}.get(source.room_type, source.room_type)
        if family in families:
            families[family].append(score)
        if score < 100:
            findings.append({"kind": "required_adjacency", "room_id": source.room_id,
                             "targets": targets, "score": score})
    for room in rooms:
        if room.room_type in ("kitchen", "dining_room"):
            target_rooms = [r for r in rooms if r.room_type in ("living_room", "hallway")]
            score = max((connections.get(room.room_id, r.room_id)["score"] for r in target_rooms), default=0)
            families["kitchen_dining"].append(score)
        elif room.room_type == "hallway":
            target_rooms = [r for r in rooms if r.room_type not in ("living_room", "hallway")]
            score = max((connections.get(room.room_id, r.room_id)["score"] for r in target_rooms), default=0)
            families["hallway"].append(score)
    weights = connections.adjacency_weights
    weighted = [(sum(values)/len(values), weights[name]) for name, values in families.items()
                if values and weights[name] > 0]
    score = sum(score*weight for score, weight in weighted)/sum(weight for _, weight in weighted) if weighted else None
    return score, findings
