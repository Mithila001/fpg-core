"""Bounded, clearance-aware hallway opening connectivity."""

from shapely.affinity import translate
from shapely.geometry import LineString


def analyze_hallways(candidate, valid, matched, policy):
    width = float(policy.data["rules"]["circulation"]["hallway_clear_width"])
    pedestrian = float(policy.data["rules"]["circulation"]["pedestrian_footprint_width"])
    tolerance = float(policy.data["numeric"]["distance_uncertainty"])
    output = {}
    for room in candidate.rooms:
        if room.type.value != "hallway" or room.id not in valid:
            continue
        shape = valid[room.id]
        openings = [o for o in candidate.openings if o.id in matched and room.id in o.rooms
                    and o.kind.value != "window" and o.role.value != "vehicle_access"]
        if len(openings) < 2:
            output[room.id] = ("undetermined", "fewer than two validated circulation openings", ())
            continue
        region = shape.buffer(-width / 2, join_style="mitre")
        parts = list(region.geoms) if region.geom_type == "MultiPolygon" else ([] if region.is_empty else [region])
        # GEOS collapses exact-width centre lines; do not turn this numerical
        # representation limit into a definitive architectural violation.
        if not parts:
            relaxed = shape.buffer(-max(0.0, width - tolerance) / 2, join_style="mitre")
            status = "fail" if relaxed.is_empty else "undetermined"
            output[room.id] = (status, "hallway centre region is empty or collapsed", ())
            continue
        connections = []
        for opening in openings:
            line = LineString([(float(p.x), float(p.y)) for p in opening.segment])
            if line.length < pedestrian:
                connections.append(set())
                continue
            a, b = line.interpolate(pedestrian / 2), line.interpolate(line.length - pedestrian / 2)
            crossing = a if a.equals(b) else LineString([a, b])
            x0, y0, x1, y1 = line.bounds
            dx, dy = (width / 2, 0) if abs(x1 - x0) < 1e-8 else (0, width / 2)
            indices = {i for i, part in enumerate(parts) for sign in (-1, 1)
                       if not crossing.intersection(translate(part.buffer(1e-8), xoff=sign * dx, yoff=sign * dy)).is_empty}
            connections.append(indices)
        if any(not item for item in connections):
            output[room.id] = ("undetermined", "clearance at one or more hallway openings cannot be established", ())
        elif not set.intersection(*connections):
            gap = min((a.distance(b) for i, a in enumerate(parts) for b in parts[i + 1:]), default=0)
            status = "fail" if gap > tolerance else "undetermined"
            output[room.id] = (status, "hallway opening connections occupy disconnected clearance regions", tuple(o.id for o in openings))
        else:
            output[room.id] = ("pass", None, tuple(o.id for o in openings))
    return output
