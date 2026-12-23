"""Directional clearance opportunities for approximate footprints."""

from shapely.geometry import box

from .spatial import lower_score


def opportunities(spec, room, rooms, direction):
    x0, y0, x1, y1 = room.shape.bounds
    horizontal = direction in ("front", "back")
    low, high = (x0, x1) if horizontal else (y0, y1)
    floor_limit = spec.floor.width if horizontal else spec.floor.length
    low, high = max(0, low), min(floor_limit, high)
    if high <= low:
        return 0.0, 0.0, 0.0
    if direction == "front":
        projection = box(low, 0, high, room.y)
    elif direction == "back":
        projection = box(low, room.y, high, spec.floor.length)
    elif direction == "left":
        projection = box(0, low, room.x, high)
    else:
        projection = box(room.x, low, spec.floor.width, high)
    intervals = []
    for other in rooms:
        if other is room:
            continue
        part = projection.intersection(other.shape)
        if part.is_empty or part.area <= 1e-12:
            continue
        bounds = part.bounds
        intervals.append((bounds[0], bounds[2]) if horizontal else (bounds[1], bounds[3]))
    intervals.sort()
    merged: list[tuple[float, float]] = []
    for start, end in intervals:
        start, end = max(low, start), min(high, end)
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    free, cursor = [], low
    for start, end in merged:
        free.append(max(0, start - cursor))
        cursor = max(cursor, end)
    free.append(max(0, high - cursor))
    return sum(free), max(free), high - low


def evaluate(spec, rooms, settings):
    config = settings["clearance"]
    directions = ("front", "back", "left", "right")
    exposures = {(room.room_id, direction): opportunities(spec, room, rooms, direction)
                 for room in rooms for direction in directions}
    measurements = []
    findings = []
    by_type: dict[str, list] = {}
    for room in rooms:
        by_type.setdefault(room.room_type, []).append(room)
    front = min(room.shape.bounds[1] for room in rooms)
    back = max(room.shape.bounds[3] for room in rooms)

    def full(room, direction):
        free, _, width = exposures[room.room_id, direction]
        return 100 * free / width if width else 0

    def length(room, direction, target):
        _, longest, width = exposures[room.room_id, direction]
        actual = min(target, width)
        measurements.append({"room_id": room.room_id, "direction": direction,
                             "reference": target, "effective_target": actual,
                             "longest": longest})
        return min(100, 100 * longest / actual) if actual else 0

    def avg(values):
        return sum(values) / len(values) if values else None

    def group_average(values):
        types = dict.fromkeys(kind for kind, _ in values)
        return avg([avg([score for kind, score in values if kind == target])
                    for target in types])

    entrance, exterior, bathroom, rear, setbacks = [], [], [], [], []
    for room in rooms:
        kind = room.room_type
        if kind == "veranda":
            value = min(full(room, "front"), max(full(room, "left"), full(room, "right"))
                        if room.orientation == "vertical" else 100)
            entrance.append((kind, value))
            if value < 100 - 1e-6:
                findings.append({"room_id": room.room_id, "rule": "entrance exposure", "score": value})
        if kind == "garage":
            value = min(full(room, "front"), max(full(room, "left"), full(room, "right")))
            entrance.append((kind, value))
            if value < 100 - 1e-6:
                findings.append({"room_id": room.room_id, "rule": "entrance exposure", "score": value})
        if kind == "living_room" and not by_type.get("veranda"):
            value = length(room, "front", config["living_front_length"])
            entrance.append((kind, value))
            if value < 100 - 1e-6:
                findings.append({"room_id": room.room_id, "rule": "living front exposure", "score": value})
        if kind in ("bedroom", "kitchen", "bathroom", "attached_bathroom"):
            candidates = directions if kind in ("bedroom", "kitchen") else ("back", "left", "right")
            target = config["bedroom_kitchen_length"] if kind in ("bedroom", "kitchen") else config["bathroom_length"]
            value = max(min(full(room, side), length(room, side, target)) for side in candidates)
            exterior.append((kind, value))
            if value < 100 - 1e-6:
                findings.append({"room_id": room.room_id, "rule": "exterior exposure", "score": value})
        if kind in ("bathroom", "attached_bathroom"):
            value = 100 - full(room, "front")
            bathroom.append((kind, value))
            if value < 100 - 1e-6:
                findings.append({"room_id": room.room_id, "rule": "bathroom front exposure", "score": value})
        if kind in ("kitchen", "hallway"):
            rear.append(length(room, "back", config["rear_length"]))
        if kind in ("garage", "veranda") or (kind == "living_room" and not by_type.get("veranda")):
            setbacks.append((kind, lower_score(max(0, room.shape.bounds[1] - front),
                                               *config["setback"][kind])))
    rear_count = config["rear_required_count"]
    rear_score = sum(sorted(rear, reverse=True)[:rear_count]) / rear_count
    families = list(zip((group_average(entrance), group_average(exterior), group_average(bathroom),
                         rear_score, group_average(setbacks)),
                        config["critical_weights"], strict=True))
    active = [(s, w) for s, w in families if s is not None and w > 0]
    critical = sum(s*w for s, w in active) / sum(w for _, w in active) if active else None
    kitchen = by_type.get("kitchen", [])
    dining = by_type.get("dining_room", [])
    bathrooms = by_type.get("bathroom", []) + by_type.get("attached_bathroom", [])
    functional = [
        avg([min(100, 100 * max(0, r.shape.bounds[3] - front) / max((back-front)*config["kitchen_rear_fraction"], 1e-6)) for r in kitchen]),
        avg([length(r, "back", config["rear_length"]) for r in kitchen]),
        avg([max(length(r, side, config["dining_length"]) for side in directions) for r in dining]),
        avg([min(100, 100 * max(0, r.shape.bounds[1] - front)/config["bathroom_setback"]) for r in bathrooms]),
    ]
    functional = list(zip(functional, config["functional_weights"], strict=True))
    applicable = [(s, w) for s, w in functional if s is not None and w > 0]
    quality = sum(s*w for s, w in applicable) / sum(w for _, w in applicable) if applicable else None
    return critical, quality, {"families": families, "functional": functional,
                               "findings": findings, "length_measurements": measurements,
                               "opportunities": [{"room_id": key[0], "direction": key[1],
                                                  "clear": v[0], "longest": v[1], "width": v[2]}
                                                 for key, v in exposures.items()]}
