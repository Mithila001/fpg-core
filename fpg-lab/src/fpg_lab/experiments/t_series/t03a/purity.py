"""Footprint-aware group purity and spanning-tree compactness."""

from math import hypot

from shapely.geometry import LineString, MultiPoint
from shapely.ops import unary_union

from .spatial import lower_score


def evaluate(rooms, settings):
    config = settings["purity"]
    details = []
    for group in config["groups"]:
        name, types, allowed = group["name"], group["members"], group["allowed"]
        weight, preferred, zero = group["weight"], group["preferred"], group["zero"]
        members = sorted((room for room in rooms if room.room_type in types),
                         key=lambda room: (room.x, room.y, room.room_id))
        if len(members) < 2 or weight <= 0:
            continue
        connected, remaining, edges = [members[0]], members[1:], []
        while remaining:
            _, _, _, a, b = min((hypot(a.x-b.x, a.y-b.y), a.room_id, b.room_id, a, b)
                                for a in connected for b in remaining)
            connected.append(b)
            remaining.remove(b)
            edges.append((a, b))
        hull = MultiPoint([(r.x, r.y) for r in members]).convex_hull
        bands = unary_union([LineString([(a.x, a.y), (b.x, b.y)]).buffer(config["connection_tolerance"])
                             for a, b in edges])
        intrusions = []
        for room in rooms:
            if room in members or room.room_type in allowed:
                continue
            direct = room.shape.intersection(bands).area / room.shape.area
            regional = room.shape.intersection(hull).area / room.shape.area
            penalty = max(config["direct_penalty"] * direct, config["regional_penalty"] * regional)
            if penalty:
                intrusions.append({"room_id": room.room_id, "penalty": penalty})
        purity = 100 * max(0, 1 - sum(i["penalty"] for i in intrusions) / len(members))
        compact = sum(lower_score(max(0, a.axis.distance(b.axis)-a.radius-b.radius),
                                  preferred, zero) for a, b in edges) / len(edges)
        score = ((config["purity_weight"] * purity + config["compactness_weight"] * compact)
                 / (config["purity_weight"] + config["compactness_weight"]))
        details.append({"group": name, "weight": weight, "score": score,
                        "purity": purity, "compactness": compact, "intrusions": intrusions})
    if not details:
        return None, details
    return sum(d["score"] * d["weight"] for d in details) / sum(d["weight"] for d in details), details
