"""Mandatory dimensions evaluation."""

from ..domain import RoomType
from ..spatial_analysis.geometry import _grid_rectangle, qualifying_rectangle
from .common import _finding, _rr


def _mandatory_room_sizes(candidate, req, policy, valid, hallways, room_analysis=None):
    results = []
    required = {item.id: item for item in req.rooms}
    size_policy = policy.data["room_sizes"]
    failures = []
    uncertain = []
    for room in candidate.rooms:
        if room.id not in required or room.id not in valid:
            continue
        spec = required[room.id]
        bounds = size_policy[spec.type.value][spec.size]
        area = valid[room.id].area
        area_uncertainty = policy.data["numeric"]["area_uncertainty"]
        if area < bounds["min_area"] - area_uncertainty or area > bounds["max_area"] + area_uncertainty:
            failures.append(_finding("DM-01", "ROOM_AREA_OUT_OF_RANGE", "Room area is outside the trusted mandatory area range.", (room.id,), area, {"min": bounds["min_area"], "max": bounds["max_area"]}, "project units²"))
        elif area < bounds["min_area"] or area > bounds["max_area"]:
            uncertain.append(_finding("DM-01", "ROOM_AREA_WITHIN_NUMERIC_UNCERTAINTY", "Room area is too close to a mandatory bound to establish satisfaction.", (room.id,), area, {"min": bounds["min_area"], "max": bounds["max_area"]}, "project units²"))
    results.append(_rr("DM-01", failures + uncertain,
                       status="undetermined" if uncertain and not failures else None,
                       reason="room area is within numeric uncertainty of a mandatory bound" if uncertain and not failures else None))
    for rule in ("DM-02", "DM-03", "DM-04"):
        rule_failures = []
        blocked = []
        measurements = {}
        applicable_targets = 0
        for room in candidate.rooms:
            if room.id not in valid:
                continue
            config = size_policy.get(room.type.value, {})
            if rule == "DM-02" and room.type.value in {"bedroom", "bathroom", "attached_bathroom", "living_room", "kitchen", "dining_room"}:
                minimum = config["min_usable_width"]
                if minimum:
                    applicable_targets += 1
                    measured = room_analysis[room.id].usable_regions(minimum, minimum) if room_analysis else None
                    witness, complete = (measured.largest.bounds if measured and measured.largest else None, measured.complete) if measured else _grid_rectangle(valid[room.id], minimum)
                    room_measurement = {"qualifying_region": witness}
                    if not complete:
                        blocked.append(room.id)
                    elif witness is None:
                        rule_failures.append(_finding(rule, "NO_USABLE_PRIMARY_REGION", "No contained primary rectangle meets the trusted minimum dimensions.", (room.id,), None, {"width": minimum, "length": minimum}, "project units"))
                    # Critical usability checks reuse this exact qualifying-region
                    # analysis; a small viable rectangle cannot conceal a room that
                    # is mostly residual geometry or a reliably measured narrow wing.
                    usability = policy.data["rules"]["room_usability"]
                    if room.type.value in usability["room_types"]:
                        if measured is None or not measured.complete or measured.coverage is None:
                            blocked.append(room.id)
                        else:
                            coverage = measured.coverage
                            room_measurement["usable_area_coverage"] = coverage
                            minimum_coverage = usability["minimum_usable_area_coverage"]
                            if coverage < minimum_coverage:
                                rule_failures.append(_finding(rule, "USABLE_AREA_COVERAGE_TOO_LOW", "The qualifying usable regions cover too little of the room area.", (room.id,), coverage, minimum_coverage, "ratio"))
                            residual_ratios = []
                            # Classify extensions against the largest qualifying core,
                            # using the same connection-width measure as functional
                            # appendage analysis. Bounds alone misclassify useful wings.
                            core = measured.largest
                            residual = valid[room.id].difference(core) if core is not None else None
                            parts = tuple(residual.geoms) if residual is not None and residual.geom_type == "MultiPolygon" else ((residual,) if residual is not None else ())
                            for part in parts:
                                if part.is_empty or part.area <= 0:
                                    continue
                                min_x, min_y, max_x, max_y = part.bounds
                                breadth = min(max_x - min_x, max_y - min_y)
                                connection_width = part.boundary.intersection(core.boundary).length if core is not None else 0.0
                                if connection_width > 1e-8 and breadth < minimum:
                                    residual_ratios.append(part.area / connection_width**2)
                            room_measurement["residual_depth_width_ratios"] = tuple(residual_ratios)
                            maximum_ratio = usability["maximum_residual_depth_width"]
                            if any(ratio > maximum_ratio for ratio in residual_ratios):
                                rule_failures.append(_finding(rule, "NARROW_RESIDUAL_EXTENSION", "A residual room region exceeds the configured depth-to-width limit.", (room.id,), max(residual_ratios), maximum_ratio, "ratio"))
                    measurements[room.id] = room_measurement
            if rule == "DM-03" and room.type == RoomType.GARAGE:
                applicable_targets += 1
                width, length = config["min_usable_width"], config["min_usable_length"]
                measured = room_analysis[room.id].usable_regions(width, length, allow_rotation=True) if room_analysis else None
                witness, complete = (measured.largest.bounds if measured and measured.largest else None, measured.complete) if measured else _grid_rectangle(valid[room.id], width, length)
                if measured is None and witness is None and complete:
                    witness, complete = _grid_rectangle(valid[room.id], length, width)
                measurements[room.id] = witness
                if not complete:
                    blocked.append(room.id)
                elif witness is None:
                    rule_failures.append(_finding(rule, "GARAGE_REGION_TOO_SMALL", "Garage lacks a contained vehicle-sized region.", (room.id,), None, {"width": width, "length": length}, "project units"))
            if rule == "DM-04" and room.type == RoomType.VERANDA:
                applicable_targets += 1
                breadth = float(config["min_usable_breadth"])
                depth = float(config["min_usable_depth"])
                measured = room_analysis[room.id].usable_regions(breadth, depth, allow_rotation=True) if room_analysis else None
                witness, complete = (measured.largest.bounds if measured and measured.largest else None, measured.complete) if measured else qualifying_rectangle(valid[room.id], breadth, depth, allow_rotation=True)
                measurements[room.id] = witness
                if not complete:
                    blocked.append(room.id)
                elif witness is None:
                    rule_failures.append(_finding(rule, "VERANDA_REGION_TOO_SMALL", "Veranda lacks a connected usable region with the required breadth and depth.", (room.id,), None, {"breadth": breadth, "depth": depth}, "project units"))
        status = "undetermined" if blocked and not rule_failures else "not_applicable" if not applicable_targets else None
        results.append(_rr(rule, rule_failures, status=status, measurements=measurements, reason="usable-region or hallway-clearance analysis is inconclusive" if blocked and not rule_failures else None))
    return results
