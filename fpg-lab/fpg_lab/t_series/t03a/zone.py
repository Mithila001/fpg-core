"""MA1-compatible center zoning and preferred footprint zoning."""

from math import hypot

from shapely.geometry import box
from shapely.ops import unary_union

from .settings import system_settings
from .spatial import lower_score


def evaluate(spec, rooms, settings):
    hard = next(item for item in system_settings()["floor_plan_solver"]["initial"]["hard_constraints"]
                if item["key"] == "room_zoning")["settings"]
    prohibited = {rule["room_type"]: set(rule["prohibited"]) for rule in hard["rules"]}
    preferred = settings["preferred_zones"]
    dx, dy = spec.floor.width / 3, spec.floor.length / 3
    cells = [box(c * dx, r * dy, (c + 1) * dx, (r + 1) * dy)
             for r in range(3) for c in range(3)]
    critical, functional, findings = [], [], []
    for room in rooms:
        col = min(2, int(room.x / dx))
        row = min(2, int(room.y / dy))
        disallowed = prohibited.get(room.room_type, set()) if hard.get("enabled", True) else set()
        cell = row * 3 + col
        if cell in disallowed:
            candidates = [i for i in range(9) if i not in disallowed]
            if not candidates:
                score = 0
            else:
                score = lower_score(min(hypot(
                    max(i % 3 - room.x / dx, 0, room.x / dx - (i % 3 + 1)),
                    max(i // 3 - room.y / dy, 0, room.y / dy - (i // 3 + 1)))
                    for i in candidates), 0, 1)
            findings.append({"room_id": room.room_id, "kind": "prohibited_zone", "cell": cell})
        else:
            score = 100
        critical.append((room.room_type, score))
        if room.room_type in preferred:
            inside = room.shape.intersection(box(0, 0, spec.floor.width, spec.floor.length))
            if inside.area:
                zone = unary_union([cells[i] for i in preferred[room.room_type]])
                functional.append((room.room_type, 100 * inside.intersection(zone).area / inside.area))
    def grouped(values):
        kinds = dict.fromkeys(kind for kind, _ in values)
        scores = [sum(v for k, v in values if k == kind) / sum(k == kind for k, _ in values)
                  for kind in kinds]
        return sum(scores) / len(scores) if scores else None
    return grouped(critical), grouped(functional), findings
