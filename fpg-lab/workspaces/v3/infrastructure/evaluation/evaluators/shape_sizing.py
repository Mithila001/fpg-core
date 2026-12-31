"""Room-shape and relative-sizing quality rules for V3."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from ..domain import Candidate, Finding, Policy, Requirements, Room, RuleResult, freeze
from ..scoring import band, decreasing, increasing, weighted_mean

_RULES = ("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03")
_MAX_RECTANGLES = 150_000  # Same bounded exhaustive witness budget as Phase 1 DM-02.


def _shape(room: Room) -> Polygon:
    return Polygon([(float(point.x), float(point.y)) for point in room.polygon.vertices])


def _result(rule_id: str, score: float | None, measurements, *, status="measured", reason=None, findings=(), applicability="applicable"):
    return RuleResult(rule_id, status, tuple(findings), freeze(measurements), reason, applicability, score)


def _finding(rule_id: str, code: str, message: str, subjects=(), actual=None, expected=None, units=None, evidence=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units, freeze(evidence))


def _rectangles(region: Polygon, min_x: float, min_y: float):
    """Enumerate vertex-aligned contained rectangles; return None on work-budget exhaustion."""
    xs = sorted({x for x, _ in region.exterior.coords[:-1]})
    ys = sorted({y for _, y in region.exterior.coords[:-1]})
    count = len(xs) * (len(xs) - 1) * len(ys) * (len(ys) - 1) // 4
    if count > _MAX_RECTANGLES:
        return None
    found = []
    for x0, x1 in combinations(xs, 2):
        if x1 - x0 < min_x:
            continue
        for y0, y1 in combinations(ys, 2):
            if y1 - y0 >= min_y:
                rect = box(x0, y0, x1, y1)
                if region.covers(rect):
                    found.append(rect)
    return found


def _minimum_dimensions(room: Room, policy: Policy) -> tuple[float, float] | None:
    sizes = policy.data["room_sizes"].get(room.type.value)
    if not sizes:
        return None
    if room.type.value == "garage":
        return float(sizes["min_usable_width"]), float(sizes["min_usable_length"])
    if room.type.value == "veranda":
        # Policy specifies minimum depth but no breadth for a quality core.
        # Do not turn the depth into an invented square-room requirement.
        return None
    if "min_usable_width" in sizes:
        width = float(sizes["min_usable_width"])
        return width, width
    return None


def _rooms_by_id(candidate: Candidate, requirements: Requirements):
    requested = {room.id: room for room in requirements.rooms}
    return tuple(sorted((room for room in candidate.rooms if room.id in requested), key=lambda room: room.id)), requested


def _shape_rules(candidate: Candidate, requirements: Requirements, policy: Policy):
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
        shape = _shape(room)
        if dimensions is None or shape.is_empty or not shape.is_valid:
            blocked.append(room.id)
            continue
        rectangles = _rectangles(shape, *dimensions)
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

    # SH-02: branch classification is intentionally blocked for non-rectangles.
    # A concavity alone cannot establish a narrow, functionally unnecessary appendage.
    rule = settings["SH-02"]
    applicable = [room for room in subjects if room.type.value in set(rule["room_types"])]
    branch_unknown = [room.id for room in applicable if len(_shape(room).exterior.coords) > 5]
    if not applicable:
        output.append(_result("SH-02", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for appendage scoring."))
    elif branch_unknown:
        output.append(_result("SH-02", None, {"unclassified_concave_rooms": tuple(branch_unknown)}, status="blocked", reason="The configured orthogonal branch decomposition is not established; concavity alone does not distinguish an inefficient appendage from a useful L-shaped region."))
    else:
        output.append(_result("SH-02", 100.0, {"classified_branches": (), "rooms_checked": tuple(room.id for room in applicable)}))

    # SH-03: true polygon edges are already free of collinear representational splits.
    rule = settings["SH-03"]
    applicable = [room for room in subjects if room.type.value in set(rule["room_types"])]
    per_room = []
    for room in applicable:
        shape = _shape(room)
        lengths = tuple(float(LineString([shape.exterior.coords[i], shape.exterior.coords[i + 1]]).length) for i in range(len(shape.exterior.coords) - 1))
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
        shape = _shape(room)
        if dimensions is None or shape.is_empty or not shape.is_valid:
            blocked.append(room.id)
            continue
        rectangles = _rectangles(shape, *dimensions)
        if rectangles is None:
            blocked.append(room.id)
            continue
        usable_area = unary_union(rectangles).area if rectangles else 0.0
        share = min(1.0, usable_area / shape.area) if shape.area else 0.0
        score = increasing(share, float(rule["zero_usable_share"]), float(rule["preferred_usable_share"]))
        per_room.append((room.id, share, score, usable_area, shape.area))
    if not applicable:
        output.append(_result("SH-04", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="No requested room type is configured for usable-area scoring."))
    elif blocked:
        output.append(_result("SH-04", None, {"measured_subjects": tuple(per_room), "blocked_subjects": tuple(blocked)}, status="blocked", reason="Complete usable-core enumeration could not be established for every applicable room."))
    else:
        score = sum(item[2] for item in per_room) / len(per_room)
        findings = tuple(_finding("SH-04", "USABLE_AREA_SHARE_LOW", "Qualifying usable cores cover less than the preferred share of the room.", (rid,), share, {"preferred_min": rule["preferred_usable_share"], "zero_at": rule["zero_usable_share"]}, "ratio", {"usable_area": usable, "room_area": area}) for rid, share, room_score, usable, area in per_room if room_score < 100)
        output.append(_result("SH-04", score, {"rooms": tuple({"room_id": rid, "usable_area_share": share, "usable_area": usable, "room_area": area, "score": s} for rid, share, s, usable, area in per_room)}, findings=findings))
    return output


def _sizing_rules(candidate: Candidate, requirements: Requirements, policy: Policy):
    subjects, requested = _rooms_by_id(candidate, requirements)
    settings = policy.data["scoring"]["rules"]
    areas = {room.id: _shape(room).area for room in subjects}
    output = []

    # No preferred bands are in the current runtime policy schema. Mandatory size
    # categories are not reused as preferences, which would count DM-01 twice.
    output.append(_result("SI-01", None, {"subjects": ()}, status="not_applicable", applicability="not_applicable", reason="The resolved policy has no explicit preferred room-area bands; mandatory room-size limits are not a quality target."))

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


def evaluate(candidate: Candidate, requirements: Requirements, policy: Policy) -> tuple[RuleResult, ...]:
    """Return SH-01..SH-04, then SI-01..SI-03 in stable rule order."""
    results = tuple(_shape_rules(candidate, requirements, policy) + _sizing_rules(candidate, requirements, policy))
    settings = policy.data["scoring"]["rules"]
    results = tuple(
        RuleResult(item.rule_id, "disabled", reason="disabled by trusted policy", applicability="disabled")
        if not settings[item.rule_id]["enabled"] else item
        for item in results
    )
    assert tuple(item.rule_id for item in results) == _RULES
    return results
