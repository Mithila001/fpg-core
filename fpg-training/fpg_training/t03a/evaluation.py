"""Evaluate one original candidate and report independent category scores."""

from . import circulation, exposure, purity, spatial, zone
from .connections import Connections, adjacency
from .geometry import footprints
from .preparation import specification_identity
from .settings import read_settings, system_settings, validate_settings


def evaluate(prepared, candidate, debug=False, settings=None, *, fixed_reserve=None):
    settings = read_settings() if settings is None else settings
    validate_settings(settings)
    size = prepared.size
    if prepared.identity != specification_identity(prepared.specification, size, settings):
        raise ValueError("Settings do not match the prepared specification")
    if not isinstance(candidate, dict) or candidate.get("specification_id") != prepared.identity:
        raise ValueError("Candidate does not match the prepared specification")
    candidate = candidate.get("points")
    if not isinstance(candidate, list):
        raise ValueError("Candidate points must be a list")
    rooms, shortfall = footprints(prepared, candidate, size, settings, fixed_reserve=fixed_reserve)
    system = system_settings()
    openings = system["ma1"]["opening_generation"]
    entrance = openings["main_entrance_policy"]
    entrance_width = max(14, entrance["minimum_shared_wall"],
                         entrance["door_width"] + 2 * entrance["minimum_clearance"])
    hall_settings = next(c for c in system["floor_plan_solver"]["initial"]["hard_constraints"]
                         if c["key"] == "hallway_dimensions")["settings"]
    non_halls = [room for room in rooms if room.room_type != "hallway"]
    bounds = (min(room.shape.bounds[0] for room in non_halls),
              min(room.shape.bounds[1] for room in non_halls),
              max(room.shape.bounds[2] for room in non_halls),
              max(room.shape.bounds[3] for room in non_halls))
    candidates = {item["room_id"]: item for item in candidate}
    span_findings = []
    for room in rooms:
        if room.room_type == "hallway":
            horizontal = room.orientation == "horizontal"
            span = bounds[2] - bounds[0] if horizontal else bounds[3] - bounds[1]
            ratio = hall_settings["horizontal_span_ratio" if horizontal else "vertical_span_ratio"]
            length = candidates[room.room_id]["length"]
            if length > ratio * span:
                span_findings.append({"room_id": room.room_id, "length": length,
                                      "reference": ratio * span})
    relations = next(c for c in system["floor_plan_solver"]["initial"]["hard_constraints"]
                     if c["key"] == "room_relations")
    connections = Connections(rooms, settings, entrance_width, relations["settings"]["minimum_overlap"])
    zc, zf, zd = zone.evaluate(prepared, rooms, settings)
    ec, ef, ed = exposure.evaluate(prepared, rooms, settings)
    oc, od = spatial.occupancy(prepared, rooms, settings)
    ds, dd = spatial.distribution(rooms, settings=settings)
    ps, pd = purity.evaluate(rooms, settings)
    rs, rd = spatial.proximity(rooms, settings)
    adj, ad = adjacency(prepared, rooms, connections)
    cc, cf, ts, cd = circulation.evaluate(
        prepared, rooms, connections, openings["policy"]["allowed_room_pairs"], settings)
    if debug:
        cd["connections"] = list(connections.cache.values())
    scores = {
        "zone": (zc, zf, zd), "clearance": (ec, ef, ed), "occupancy": (oc, None, od),
        "distribution": (None, ds, dd), "purity": (None, ps, pd),
        "proximity": (None, rs, rd), "adjacency": (adj, None, ad),
        "circulation": (cc, cf, cd), "traffic": (None, ts, cd["traffic"]),
    }
    denominators = [sum(settings["weights"][key][i] for key, value in scores.items()
                        if value[i] is not None) for i in (0, 1)]
    result = {}
    totals = [0., 0.]
    for key, (critical, functional, details) in scores.items():
        contribution = []
        for index, score in enumerate((critical, functional)):
            points = (score / 100 * (60, 40)[index] * settings["weights"][key][index]
                      / denominators[index]) if score is not None and denominators[index] else 0
            contribution.append(points)
            totals[index] += points
        result[key] = {"critical": critical, "functional": functional,
                       "critical_contribution": contribution[0], "functional_contribution": contribution[1],
                       "details": details}
    return {"score": sum(totals), "critical_score": totals[0] / .6,
            "functional_score": totals[1] / .4, "critical_contribution": totals[0],
            "functional_contribution": totals[1], "evaluators": result,
            "area_shortfall": shortfall, "hallway_span_findings": span_findings,
            "footprints": [{"room_id": room.room_id, "room_type": room.room_type,
                            "center": [room.x, room.y], "nominal_area": room.nominal_area,
                            "radius": room.radius, "orientation": room.orientation,
                            "axis": list(room.axis.coords)} for room in rooms]}
