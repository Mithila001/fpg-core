"""Decode normalized room-centre actions using MA2's effective 3×3 zoning."""
import math


def cell_coordinate(cell, offset, span):
    point = min(span, (cell + offset) * span / 3)
    # Keep rounding at an internal edge on the intended side of the half-open cell.
    while cell < 2 and (point >= (cell + 1) * span / 3 or 3 * point / span >= cell + 1):
        point = math.nextafter(point, -math.inf)
    while point < cell * span / 3 or 3 * point / span < cell:
        point = math.nextafter(point, math.inf)
    return point


def zone_hints(snapshot, room_ids, action):
    spec = snapshot["input"]["specification"]
    floor = spec["floor"]
    rooms = {str(room["id"]): room["room_type"] for room in spec["rooms"] if room["room_type"] != "hallway"}
    if set(room_ids) != rooms.keys():
        raise ValueError("Prepared room inventory differs from the zone hint contract")
    zoning = next((item["settings"] for item in snapshot["effective_solver"]["initial"]["hard_constraints"]
                   if item["key"] == "room_zoning"), None)
    if zoning is None or not zoning.get("enabled", True):
        raise ValueError("V2 hints require enabled room zoning")
    prohibited = {rule["room_type"]: set(rule["prohibited"]) for rule in zoning["rules"]}
    result = {}
    for index, room_id in enumerate(room_ids):
        blocked = prohibited.get(rooms[room_id], ())
        allowed = [(row, [column for column in range(3) if 3 * row + column not in blocked])
                   for row in range(3)]
        allowed = [(row, columns) for row, columns in allowed if columns]
        if not allowed:
            raise ValueError(f"No allowed hint cells for room {room_id!r}")
        # Weight the y intervals by row width and give each allowed column equal x width.
        # Uniform normalized actions then give every allowed cell equal probability.
        y = (float(action[2 * index + 1]) + 1) * 0.5 * sum(len(columns) for _, columns in allowed)
        for row, columns in allowed[:-1]:
            if y < len(columns):
                break
            y -= len(columns)
        else:
            row, columns = allowed[-1]
        x = (float(action[2 * index]) + 1) * 0.5 * len(columns)
        column_index = min(int(x), len(columns) - 1)
        result[room_id] = (cell_coordinate(columns[column_index], x - column_index, floor["width"]),
                           cell_coordinate(row, y / len(columns), floor["length"]))
    return result
