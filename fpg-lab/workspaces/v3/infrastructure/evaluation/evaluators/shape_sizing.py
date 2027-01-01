"""Room-shape and relative-sizing quality rules for V3."""

from __future__ import annotations

from collections import defaultdict

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..domain import Candidate, Finding, Policy, Requirements, Room, RuleResult, freeze
from ..scoring import band, decreasing, increasing, weighted_mean
from ..spatial_analysis.geometry import _contained_rectangles
from ..spatial_analysis.rooms import analyze_rooms

_RULES = ("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03")
_MAX_RECTANGLES = 150_000  # Same bounded exhaustive witness budget as Phase 1 DM-02.


def _shape(room: Room) -> Polygon:
    return Polygon([(float(point.x), float(point.y)) for point in room.polygon.vertices])


def _result(rule_id: str, score: float | None, measurements, *, status="measured", reason=None, findings=(), applicability="applicable"):
    return RuleResult(rule_id, status, tuple(findings), freeze(measurements), reason, applicability, score)


def _finding(rule_id: str, code: str, message: str, subjects=(), actual=None, expected=None, units=None, evidence=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units, freeze(evidence))


def _rectangles(region: Polygon, min_x: float, min_y: float):
    rectangles = _contained_rectangles(region, min_x, min_y, work_limit=_MAX_RECTANGLES)
    return None if rectangles is None else list(rectangles)


def _minimum_dimensions(room: Room, policy: Policy) -> tuple[float, float] | None:
    sizes = policy.data["room_sizes"].get(room.type.value)
    if not sizes:
        return None
    if room.type.value == "garage":
        return float(sizes["min_usable_width"]), float(sizes["min_usable_length"])
    if room.type.value == "veranda":
        if "min_usable_breadth" not in sizes or "min_usable_depth" not in sizes:
            return None
        return float(sizes["min_usable_breadth"]), float(sizes["min_usable_depth"])
    if "min_usable_width" in sizes:
        width = float(sizes["min_usable_width"])
        return width, width
    return None


def _rooms_by_id(candidate: Candidate, requirements: Requirements):
    requested = {room.id: room for room in requirements.rooms}
    return tuple(sorted((room for room in candidate.rooms if room.id in requested), key=lambda room: room.id)), requested


def _usable_rectangles(shape, dimensions):
    rectangles = _rectangles(shape, *dimensions)
    if rectangles is None or dimensions[0] == dimensions[1]:
        return rectangles
    rotated = _rectangles(shape, dimensions[1], dimensions[0])
    return None if rotated is None else rectangles + rotated


def _shape_rules(candidate: Candidate, requirements: Requirements, policy: Policy, room_analysis=None):
    subjects, requested = _rooms_by_id(candidate, requirements)
    settings = policy.data["scoring"]["rules"]
    output = []

    # SH-01: maximum usable core rectangle aspect, not the room bounding box.
    rule = settings["SH-01"]
    allowed = set(rule["room_types"])
    applicable = [room for room in subjects if room.type.value in allowed]
    per_room = []
    blocked = []
    for room in applicable:
        dimensions = _minimum_dimensions(room, policy)
        shape = room_analysis[room.id].shape if room_analysis else _shape(room)
        if dimensions is None or shape.is_empty or not shape.is_valid:
            blocked.append(room.id)
            continue
        usable = room_analysis[room.id].usable_regions(*dimensions, allow_rotation=True) if room_analysis else None
        rectangles = list(usable.rectangles) if usable and usable.complete else None if usable else _usable_rectangles(shape, dimensions)
        if rectangles is None:
            blocked.append(room.id)
            continue
        if not rectangles:
            blocked.append(room.id)
            continue
        core = min(rectangles, key=lambda rect: (-rect.area, max(rect.bounds[2] - rect.bounds[0], rect.bounds[3] - rect.bounds[1]) / min(rect.bounds[2] - rect.bounds[0], rect.bounds[3] - rect.bounds[1]), rect.bounds))
        width, height = core.bounds[2] - core.bounds[0], core.bounds[3] - core.bounds[1]
        aspect = max(width, height) / min(width, height)
        per_room.append((room.id, aspect, decreasing(aspect, float(rule["preferred_aspect"]), float(rule["zero_aspect"])), core.bounds))
    if not applicable:
        output.append(_result("SH-01", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for ordinary-room proportion scoring."))
    elif blocked:
        output.append(_result("SH-01", None, {"measured_subjects": tuple(per_room), "blocked_subjects": tuple(blocked)}, status="blocked", reason="A qualifying usable core could not be established for every applicable room."))
    else:
        score = sum(item[2] for item in per_room) / len(per_room)
        findings = tuple(_finding("SH-01", "ROOM_PROPORTION_OUTSIDE_PREFERENCE", "The largest qualifying usable core is more elongated than the preferred proportion.", (room_id,), aspect, {"preferred_max": rule["preferred_aspect"], "zero_at": rule["zero_aspect"]}, "ratio", {"core_bounds": bounds}) for room_id, aspect, room_score, bounds in per_room if room_score < 100)
        output.append(_result("SH-01", score, {"rooms": tuple({"room_id": rid, "core_aspect": aspect, "score": s, "core_bounds": bounds} for rid, aspect, s, bounds in per_room)}, findings=findings))

    # ponytail: largest-core decomposition can group complex wings; upgrade to bounded branch partitioning when needed.
    rule = settings["SH-02"]
    applicable = [room for room in subjects if room.type.value in set(rule["room_types"])]
    records, blocked = [], []
    for room in applicable:
        shape = room_analysis[room.id].shape if room_analysis else _shape(room)
        dimensions = _minimum_dimensions(room, policy)
        if dimensions is None or shape.is_empty or not shape.is_valid:
            blocked.append(room.id)
            continue
        usable = room_analysis[room.id].usable_regions(*dimensions, allow_rotation=True) if room_analysis else None
        rectangles = list(usable.rectangles) if usable and usable.complete else None if usable else _usable_rectangles(shape, dimensions)
        if not rectangles:
            blocked.append(room.id)
            continue
        core = max(rectangles, key=lambda rect: rect.area)
        remainder = shape.difference(core)
        parts = list(remainder.geoms) if remainder.geom_type == "MultiPolygon" else ([] if remainder.is_empty else [remainder])
        branches = []
        for part in parts:
            if part.geom_type != "Polygon" or part.area <= 1e-8:
                continue
            x0, y0, x1, y1 = part.bounds
            breadth = min(x1-x0, y1-y0)
            connection = part.boundary.intersection(core.boundary).length
            if connection <= 1e-8:
                blocked.append(room.id)
                break
            depth = part.area / connection
            ratio = depth / connection
            score = 100.0 if breadth >= min(dimensions) else decreasing(ratio, rule["preferred_depth_width"], rule["zero_depth_width"])
            branches.append({"area": part.area, "breadth": breadth, "connection_width": connection, "depth_to_connection": ratio, "score": score})
        else:
            weighted = sum(item["score"] * item["area"] for item in branches) / sum(item["area"] for item in branches) if branches else 100.0
            worst = min((item["score"] for item in branches), default=100.0)
            weight = float(rule["worst_branch_weight"])
            records.append({"room_id": room.id, "branches": branches, "score": weight * worst + (1-weight) * weighted})
    if not applicable:
        output.append(_result("SH-02", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for appendage scoring."))
    elif blocked:
        output.append(_result("SH-02", None, {"rooms": records, "blocked_subjects": tuple(blocked)}, status="blocked", reason="The room core or residual branch connections could not be classified."))
    else:
        output.append(_result("SH-02", sum(item["score"] for item in records) / len(records), {"rooms": records, "method": "largest contained core and residual wings"}))

    # SH-03 uses normalized walls so extra collinear vertices do not change quality.
    rule = settings["SH-03"]
    applicable = [room for room in subjects if room.type.value in set(rule["room_types"])]
    per_room = []
    for room in applicable:
        lengths = tuple(float(wall.length) for wall in room_analysis[room.id].wall_segments)
        perimeter = sum(lengths)
        short = tuple(length for length in lengths if length < float(rule["short_wall_length"]))
        share = sum(short) / perimeter if perimeter else 0.0
        score = decreasing(share, float(rule["preferred_short_perimeter_share"]), float(rule["zero_short_perimeter_share"]))
        per_room.append((room.id, share, score, lengths))
    if not applicable:
        output.append(_result("SH-03", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for short-wall scoring."))
    else:
        score = sum(item[2] for item in per_room) / len(per_room)
        findings = tuple(_finding("SH-03", "SHORT_WALL_SHARE_HIGH", "Short residual wall segments exceed the preferred share of room perimeter.", (rid,), share, {"preferred_max": rule["preferred_short_perimeter_share"], "zero_at": rule["zero_short_perimeter_share"]}, "ratio", {"edge_lengths": lengths}) for rid, share, room_score, lengths in per_room if room_score < 100)
        output.append(_result("SH-03", score, {"rooms": tuple({"room_id": rid, "short_wall_share": share, "score": s, "edge_lengths": lengths} for rid, share, s, lengths in per_room)}, findings=findings))

    # SH-04: coverage by the union of all qualifying contained primary rectangles.
    rule = settings["SH-04"]
    applicable = [room for room in subjects if room.type.value in set(rule["room_types"])]
    per_room = []
    blocked = []
    for room in applicable:
        dimensions = _minimum_dimensions(room, policy)
        shape = room_analysis[room.id].shape if room_analysis else _shape(room)
        if dimensions is None or shape.is_empty or not shape.is_valid:
            blocked.append(room.id)
            continue
        usable = room_analysis[room.id].usable_regions(*dimensions, allow_rotation=True) if room_analysis else None
        rectangles = list(usable.rectangles) if usable and usable.complete else None if usable else _usable_rectangles(shape, dimensions)
        if rectangles is None:
            blocked.append(room.id)
            continue
        usable_geometry = usable.union if usable else unary_union(rectangles) if rectangles else None
        usable_area = usable_geometry.area if usable_geometry is not None else 0.0
        residual = usable.residual if usable else shape.difference(usable_geometry) if usable_geometry is not None else shape
        residual_parts = tuple(residual.geoms) if residual.geom_type == "MultiPolygon" else (() if residual.is_empty else (residual,))
        residual_regions = tuple({"area": float(part.area), "bounds": tuple(map(float, part.bounds)),
                                  "minimum_bbox_breadth": min(part.bounds[2] - part.bounds[0], part.bounds[3] - part.bounds[1])}
                                 for part in residual_parts)
        share = min(1.0, usable_area / shape.area) if shape.area else 0.0
        score = increasing(share, float(rule["zero_usable_share"]), float(rule["preferred_usable_share"]))
        per_room.append((room.id, share, score, usable_area, shape.area, residual_regions))
    if not applicable:
        output.append(_result("SH-04", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for usable-area scoring."))
    elif blocked:
        output.append(_result("SH-04", None, {"measured_subjects": tuple(per_room), "blocked_subjects": tuple(blocked)}, status="blocked", reason="Complete usable-core enumeration could not be established for every applicable room."))
    else:
        score = sum(item[2] for item in per_room) / len(per_room)
        findings = tuple(_finding("SH-04", "USABLE_AREA_SHARE_LOW", "Qualifying usable cores cover less than the preferred share of the room.", (rid,), share, {"preferred_min": rule["preferred_usable_share"], "zero_at": rule["zero_usable_share"]}, "ratio", {"usable_area": usable, "room_area": area}) for rid, share, room_score, usable, area, _residual in per_room if room_score < 100)
        output.append(_result("SH-04", score, {"rooms": tuple({"room_id": rid, "usable_area_share": share, "usable_area": usable, "room_area": area, "residual_regions": residual, "score": s} for rid, share, s, usable, area, residual in per_room)}, findings=findings))
    return output


def _sizing_rules(candidate: Candidate, requirements: Requirements, policy: Policy, room_analysis=None):
    subjects, requested = _rooms_by_id(candidate, requirements)
    settings = policy.data["scoring"]["rules"]
    areas = {room.id: room_analysis[room.id].area if room_analysis else _shape(room).area for room in subjects}
    output = []

    rule = settings["SI-01"]
    bands = rule.get("preferred_area_bands", {})
    measurements = []
    for room in subjects:
        spec = requested[room.id]
        limits = bands.get(f"{spec.type.value}_{spec.size}")
        if limits is None:
            continue
        lower, upper = float(limits["min"]), float(limits["max"])
        area = areas[room.id]
        score = band(area, lower * rule["lower_zero_factor"], lower, upper, upper * rule["upper_zero_factor"])
        measurements.append({"room_id": room.id, "area": area, "preferred_min": lower, "preferred_max": upper, "score": score})
    if measurements:
        output.append(_result("SI-01", sum(item["score"] for item in measurements) / len(measurements), {"rooms": measurements}))
    else:
        output.append(_result("SI-01", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No applicable preferred room-area band is configured."))

    rule = settings["SI-02"]
    req_by_type_size = defaultdict(list)
    for room in requirements.rooms:
        req_by_type_size[(room.type.value, room.size)].append(room.id)
    relation_scores = []
    relation_measurements = []
    for relation_id, relation in sorted(rule["relations"].items()):
        compared_type, reference_type = relation["compared_type"], relation["reference_type"]
        categories = sorted({size for kind, size in req_by_type_size if kind == compared_type} & {size for kind, size in req_by_type_size if kind == reference_type})
        for size in categories:
            left_ids = [rid for rid in req_by_type_size[(compared_type, size)] if rid in areas]
            right_ids = [rid for rid in req_by_type_size[(reference_type, size)] if rid in areas]
            if not left_ids or not right_ids:
                continue
            left = sum(areas[rid] for rid in left_ids) / len(left_ids)
            right = sum(areas[rid] for rid in right_ids) / len(right_ids)
            if right <= 0:
                continue
            ratio = left / right
            lower, upper = relation.get("min_ratio"), relation.get("max_ratio")
            if lower is not None and upper is not None:
                delta = float(rule["full_penalty_ratio_delta"])
                score = band(ratio, float(lower) - delta, float(lower), float(upper), float(upper) + delta)
            elif lower is not None:
                score = increasing(ratio, float(lower) - float(rule["full_penalty_ratio_delta"]), float(lower))
            else:
                score = decreasing(ratio, float(upper), float(upper) + float(rule["full_penalty_ratio_delta"]))
            relation_scores.append((score, float(relation.get("weight", 1))))
            relation_measurements.append({"relation": relation_id, "size": size, "compared_ids": tuple(sorted(left_ids)), "reference_ids": tuple(sorted(right_ids)), "ratio": ratio, "preferred_min": lower, "preferred_max": upper, "score": score})
    score = weighted_mean(relation_scores)
    if score is None:
        output.append(_result("SI-02", None, {"relations": ()}, status="not_applicable", applicability="not_applicable", reason="No configured relation has comparable requested room groups in the same size category."))
    else:
        findings = tuple(_finding("SI-02", "ROOM_SIZE_RELATION_OUTSIDE_BAND", "Comparable functional room areas are outside their configured proportion band.", item["compared_ids"] + item["reference_ids"], item["ratio"], {"min_ratio": item["preferred_min"], "max_ratio": item["preferred_max"]}, "ratio") for item in relation_measurements if item["score"] < 100)
        output.append(_result("SI-02", score, {"relations": tuple(relation_measurements)}, findings=findings))

    rule = settings["SI-03"]
    type_measurements = []
    scores = []
    for type_name in ("bedroom", "bathroom", "attached_bathroom"):
        config = rule[type_name]
        by_size = defaultdict(list)
        for room in requirements.rooms:
            if room.type.value == type_name and room.id in areas:
                by_size[room.size].append(room.id)
        for size, ids in sorted(by_size.items()):
            if len(ids) < 2:
                continue
            spread = max(areas[rid] for rid in ids) / min(areas[rid] for rid in ids) - 1
            score = decreasing(spread, float(config["preferred_spread"]), float(config["zero_spread"]))
            scores.append(score)
            type_measurements.append({"room_type": type_name, "size": size, "room_ids": tuple(sorted(ids)), "spread": spread, "score": score})
    if not scores:
        output.append(_result("SI-03", None, {"groups": ()}, status="not_applicable", applicability="not_applicable", reason="No same-type rooms share a requested size category."))
    else:
        score = sum(scores) / len(scores)
        findings = tuple(_finding("SI-03", "COMPARABLE_ROOM_SIZE_SPREAD_HIGH", "Comparable rooms of the same requested size category differ more than preferred.", item["room_ids"], item["spread"], {"preferred_max": rule[item["room_type"]]["preferred_spread"], "zero_at": rule[item["room_type"]]["zero_spread"]}, "ratio_delta") for item in type_measurements if item["score"] < 100)
        output.append(_result("SI-03", score, {"groups": tuple(type_measurements)}, findings=findings))
    return output


def evaluate(candidate: Candidate, requirements: Requirements, policy: Policy, *, room_analysis=None) -> tuple[RuleResult, ...]:
    """Return SH-01..SH-04, then SI-01..SI-03 in stable rule order."""
    if room_analysis is None:
        room_analysis = analyze_rooms({room.id: _shape(room) for room in candidate.rooms})
    results = tuple(_shape_rules(candidate, requirements, policy, room_analysis) + _sizing_rules(candidate, requirements, policy, room_analysis))
    settings = policy.data["scoring"]["rules"]
    results = tuple(
        RuleResult(item.rule_id, "disabled", reason="disabled by trusted policy", applicability="disabled")
        if not settings[item.rule_id]["enabled"] else item
        for item in results
    )
    assert tuple(item.rule_id for item in results) == _RULES
    return results
