"""Quality rules for exterior placement and supplied openings.

The measurements here are geometric proxies over the candidate as submitted.
They do not infer daylight, ventilation, privacy sightlines, or route usability.
"""

from __future__ import annotations

from math import hypot

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from ..domain import Candidate, Finding, Policy, Requirements, Room, RoomType, RuleResult, freeze
from ..scoring import decreasing, increasing, weighted_mean
from ..spatial_analysis.openings import wall_run_clearances
from ..spatial_analysis.opening_geometry import resolve_opening_policy

_EPS = 1e-7
_FRONT = {"south": (0, -1), "north": (0, 1), "west": (-1, 0), "east": (1, 0)}


def _shape(room: Room) -> Polygon:
    return Polygon([(float(p.x), float(p.y)) for p in room.polygon.vertices])


def _finding(rule_id: str, code: str, message: str, subjects=(), actual=None, expected=None, units=None, evidence=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units, freeze(evidence))


def _result(rule_id, score, measurements, *, findings=(), status="measured", reason=None, applicability="applicable"):
    return RuleResult(rule_id, status, tuple(findings), freeze(measurements), reason, applicability, score)


def _na(rule_id, reason, measurements=None):
    return _result(rule_id, None, measurements or {}, status="not_applicable", reason=reason, applicability="not_applicable")


def _blocked(rule_id, reason, measurements=None):
    return _result(rule_id, None, measurements or {}, status="blocked", reason=reason, applicability="unknown")


def _disabled(rule_id):
    return _result(rule_id, None, {}, status="disabled", reason="Disabled by trusted quality policy.", applicability="disabled")


def _front_projection(geometry, front: str) -> tuple[float, float]:
    """Return extent endpoints projected from the front toward the rear."""
    dx, dy = _FRONT[front]
    minx, miny, maxx, maxy = geometry.bounds
    corners = ((minx, miny), (minx, maxy), (maxx, miny), (maxx, maxy))
    projections = [x * dx + y * dy for x, y in corners]
    return min(projections), max(projections)


def _front_distance(room_shape, footprint, front: str) -> float:
    _, front_edge = _front_projection(footprint, front)
    _, room_front = _front_projection(room_shape, front)
    return max(0.0, front_edge - room_front)


def _rear_fraction(room_shape, footprint, front: str) -> float:
    dx, dy = _FRONT[front]
    # half-plane starts at the midpoint of the actual occupied longitudinal extent
    minx, miny, maxx, maxy = footprint.bounds
    pad = max(maxx - minx, maxy - miny, 1.0) + 1.0
    if dx:
        mid = (minx + maxx) / 2
        cut = box(minx - pad, miny - pad, mid, maxy + pad) if dx > 0 else box(mid, miny - pad, maxx + pad, maxy + pad)
    else:
        mid = (miny + maxy) / 2
        cut = box(minx - pad, miny - pad, maxx + pad, mid) if dy > 0 else box(minx - pad, mid, maxx + pad, maxy + pad)
    area = room_shape.area
    return room_shape.intersection(cut).area / area if area > _EPS else 0.0


def _boundary_lines(geometry):
    if geometry.geom_type == "LineString":
        yield geometry
    elif geometry.geom_type == "MultiLineString":
        yield from geometry.geoms
    elif geometry.geom_type == "GeometryCollection":
        for child in geometry.geoms:
            yield from _boundary_lines(child)


def _exterior_for_room(room: Room, shapes: dict[str, Polygon], footprint):
    shape = shapes[room.id]
    return shape.boundary.intersection(footprint.boundary)


def _span_lengths(lines):
    values = []
    for line in _boundary_lines(lines):
        coords = list(line.coords)
        if len(coords) < 2:
            continue
        for a, b in zip(coords, coords[1:], strict=False):
            length = hypot(b[0] - a[0], b[1] - a[1])
            if length > _EPS:
                values.append((a, b, length))
    return values


def _longest_collinear(spans):
    groups = {}
    for a, b, _ in spans:
        axis = 0 if abs(a[1] - b[1]) <= _EPS else 1
        fixed = round(a[1 - axis], 7)
        start, end = sorted((a[axis], b[axis]))
        groups.setdefault((axis, fixed), []).append((start, end))
    longest = 0.0
    for intervals in groups.values():
        intervals.sort()
        start = end = None
        for lo, hi in intervals:
            if start is None:
                start, end = lo, hi
            elif lo <= end + _EPS:
                end = max(end, hi)
            else:
                longest = max(longest, end - start)
                start, end = lo, hi
        if start is not None:
            longest = max(longest, end - start)
    return longest


def _rear_span(room, shapes, footprint, front):
    rear_axis = 0 if front in {"east", "west"} else 1
    front_dx, front_dy = _FRONT[front]
    rear_dx, rear_dy = -front_dx, -front_dy
    spans = _span_lengths(_exterior_for_room(room, shapes, footprint))
    # A rear-facing wall runs transverse to the front/rear axis.
    eligible = []
    for a, b, length in spans:
        if abs(a[rear_axis] - b[rear_axis]) > _EPS:
            continue
        midpoint = Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        outside = Point(midpoint.x + rear_dx * 1e-5, midpoint.y + rear_dy * 1e-5)
        inside = Point(midpoint.x - rear_dx * 1e-5, midpoint.y - rear_dy * 1e-5)
        if not footprint.covers(outside) and footprint.covers(inside):
            eligible.append((a, b, length))
    return _longest_collinear(eligible)


def _longest_exterior_span(room, shapes, footprint):
    return _longest_collinear(_span_lengths(_exterior_for_room(room, shapes, footprint)))


def _opening_line(opening):
    return LineString([(float(p.x), float(p.y)) for p in opening.segment])


def _matched_openings(candidate, shapes, footprint, matched_ids=None):
    room_by_id = {room.id: room for room in candidate.rooms}
    matched = []
    for opening in sorted(candidate.openings, key=lambda item: item.id):
        if matched_ids is not None and opening.id not in matched_ids:
            continue
        line = _opening_line(opening)
        if line.length <= _EPS or any(owner not in shapes for owner in opening.rooms):
            continue
        owners = [shapes[owner] for owner in opening.rooms]
        if matched_ids is None:
            if not all(shape.boundary.buffer(_EPS).covers(line) for shape in owners):
                continue
            if len(owners) == 2 and not owners[0].boundary.intersection(owners[1].boundary).buffer(_EPS).covers(line):
                continue
            if len(owners) == 1 and not footprint.boundary.buffer(_EPS).covers(line):
                continue
        if opening.kind.value == "window" and (len(owners) != 1 or opening.role.value != "daylight"):
            continue
        matched.append((opening, line, room_by_id[opening.rooms[0]]))
    return matched


def _approach_aligned(opening, line, footprint, front):
    dx, dy = _FRONT[front]
    _, edge = _front_projection(footprint, front)
    midpoint = line.interpolate(0.5, normalized=True)
    # The portal must lie on the building's actual frontmost silhouette.
    projection = midpoint.x * dx + midpoint.y * dy
    return abs(projection - edge) <= _EPS


def _rear_aligned(line, footprint, front):
    front_dx, front_dy = _FRONT[front]
    rear_dx, rear_dy = -front_dx, -front_dy
    midpoint = line.interpolate(0.5, normalized=True)
    outside = Point(midpoint.x + rear_dx * 1e-5, midpoint.y + rear_dy * 1e-5)
    inside = Point(midpoint.x - rear_dx * 1e-5, midpoint.y - rear_dy * 1e-5)
    return not footprint.covers(outside) and footprint.covers(inside)


def _opening_clearance(opening, line, shape):
    """Compatibility-shaped view of the shared owner wall-run measurement."""
    runs = wall_run_clearances(line, ((opening.rooms[0], shape),), _EPS)
    if not runs:
        return None
    run = runs[0]
    return run["start_clearance"], run["end_clearance"], line.length


def _rule_config(policy, rule_id):
    return policy.data["scoring"]["rules"][rule_id]


def _placement_rules(candidate, requirements, policy, shapes, footprint, exposure_analysis=None):
    front = requirements.front
    results = []
    cfg = _rule_config(policy, "EX-03")
    eligible = [r for r in candidate.rooms if r.type.value in cfg["eligible_types"]] if cfg["enabled"] else []
    if not cfg["enabled"]:
        results.append(_disabled("EX-03"))
    elif eligible:
        records = []
        scores = []
        for room in eligible:
            span = (dict(exposure_analysis[room.id].directional_longest).get({"south": "north", "north": "south", "east": "west", "west": "east"}[front], 0.0)
                    if exposure_analysis else _rear_span(room, shapes, footprint, front))
            scores.append(increasing(span, cfg["zero_rear_length"], cfg["preferred_rear_length"]))
            records.append({"room_id": room.id, "rear_exterior_span": span})
        results.append(_result("EX-03", weighted_mean([(s, 1) for s in scores]), {"rooms": records, "unit": "project units"}))
    else:
        results.append(_na("EX-03", "No kitchen or configured circulation room is present."))

    cfg = _rule_config(policy, "PL-01")
    records, scores = [], []
    for room in (candidate.rooms if cfg["enabled"] else ()):
        key = room.type.value
        if key not in {"living_room", "veranda", "garage"} or key not in cfg:
            continue
        setback = exposure_analysis[room.id].front_setback if exposure_analysis else _front_distance(shapes[room.id], footprint, front)
        settings = cfg[key]
        scores.append(decreasing(setback, settings["preferred_setback"], settings["zero_setback"]))
        records.append({"room_id": room.id, "type": key, "front_setback": setback})
    results.append(_disabled("PL-01") if not cfg["enabled"] else _result("PL-01", weighted_mean([(s, 1) for s in scores]), {"rooms": records, "unit": "project units"}) if scores else _na("PL-01", "No configured living room, veranda, or garage is present."))

    cfg = _rule_config(policy, "PL-02")
    kitchens = [r for r in candidate.rooms if r.type == RoomType.KITCHEN] if cfg["enabled"] else []
    if not cfg["enabled"]:
        results.append(_disabled("PL-02"))
    elif kitchens:
        records, scores = [], []
        for room in kitchens:
            share = exposure_analysis[room.id].rear_area_fraction if exposure_analysis else _rear_fraction(shapes[room.id], footprint, front)
            scores.append(increasing(share, cfg["zero_rear_share"], cfg["preferred_rear_share"]))
            records.append({"room_id": room.id, "rear_area_share": share})
        results.append(_result("PL-02", weighted_mean([(s, 1) for s in scores]), {"rooms": records}))
    else:
        results.append(_na("PL-02", "No kitchen is present."))

    cfg = _rule_config(policy, "EX-04")
    bathroom_types = set(cfg["room_types"])
    records, scores = [], []
    for room in (candidate.rooms if cfg["enabled"] else ()):
        if room.type.value not in bathroom_types:
            continue
        setback = exposure_analysis[room.id].front_setback if exposure_analysis else _front_distance(shapes[room.id], footprint, front)
        scores.append((increasing(setback, 0.0, cfg["preferred_setback"]), 1.0))
        records.append({"room_id": room.id, "front_setback": setback})
    results.append(_disabled("EX-04") if not cfg["enabled"] else _result("EX-04", weighted_mean(scores), {"rooms": records, "unit": "project units"}) if scores else _na("EX-04", "No configured bathroom type is present."))

    cfg = _rule_config(policy, "EX-05")
    dining_types = set(cfg["room_types"])
    records, scores = [], []
    for room in (candidate.rooms if cfg["enabled"] else ()):
        if room.type.value not in dining_types:
            continue
        span = exposure_analysis[room.id].longest_span if exposure_analysis else _longest_exterior_span(room, shapes, footprint)
        scores.append((increasing(span, 0.0, cfg["preferred_exposure"]), 1.0))
        records.append({"room_id": room.id, "longest_continuous_exterior_span": span})
    results.append(_disabled("EX-05") if not cfg["enabled"] else _result("EX-05", weighted_mean(scores), {"rooms": records, "unit": "project units"}) if scores else _na("EX-05", "No configured dining type is present."))
    return results


def _service_entrance_placement(candidate, policy, shapes, footprint, front, matched_ids):
    cfg = _rule_config(policy, "EX-06")
    if not cfg["enabled"]:
        return _disabled("EX-06")
    entries = [(opening, line) for opening, line, _ in
               _matched_openings(candidate, shapes, footprint, matched_ids)
               if opening.role.value in cfg["eligible_roles"]]
    if not entries:
        return _na("EX-06", "No configured entrance role is present.")
    rows = []
    for opening, line in entries:
        aligned = _rear_aligned(line, footprint, front)
        rows.append({"opening_id": opening.id, "role": opening.role.value,
                     "rear_aligned": aligned, "score": 100.0 if aligned else 0.0})
    return _result("EX-06", weighted_mean([(row["score"], 1.0) for row in rows]),
                   {"entrances": rows, "measurement": "footprint-relative rear silhouette alignment"})


def _opening_rules(candidate, policy, shapes, footprint, front, matched_ids=None, navigation=None, opening_analysis=None, exposure_analysis=None):
    if all(not _rule_config(policy, rule_id)["enabled"] for rule_id in ("OP-08", "OP-09", "OP-10", "OP-11", "OP-12")):
        return [_disabled(rule_id) for rule_id in ("OP-08", "OP-09", "OP-10", "OP-11", "OP-12")]
    matched = _matched_openings(candidate, shapes, footprint, matched_ids)
    opening_by_id = opening_analysis.by_id() if opening_analysis else {}
    by_room = {}
    for opening, line, owner in matched:
        by_room.setdefault(owner.id, []).append((opening, line, owner))
    results = []

    cfg = _rule_config(policy, "OP-08")
    records, scores = [], []
    for room in (candidate.rooms if cfg["enabled"] else ()):
        preferred = cfg["preferred_total_window_width"].get(room.type.value)
        if preferred is None:
            continue
        exterior_span = exposure_analysis[room.id].longest_span if exposure_analysis else _longest_exterior_span(room, shapes, footprint)
        if room.type.value == "hallway" and exterior_span < cfg["hallway_min_exterior_exposure"]:
            continue
        width = sum(line.length for opening, line, _ in by_room.get(room.id, ()) if opening.kind.value == "window")
        scores.append(increasing(width, 0.0, preferred))
        records.append({"room_id": room.id, "valid_window_width": width, "preferred_width": preferred})
    results.append(_disabled("OP-08") if not cfg["enabled"] else _result("OP-08", weighted_mean([(s, 1) for s in scores]), {"rooms": records, "unit": "project units"}) if scores else _na("OP-08", "No room type with a configured window preference is applicable."))

    cfg = _rule_config(policy, "OP-09")
    records, scores, opening_findings, incomplete = [], [], [], []
    room_by_id = {room.id: room for room in candidate.rooms}
    for opening, line, _owner in (matched if cfg["enabled"] else ()):
        if opening.kind.value == "passage":
            # Wide public openings are exempt from the residual-wall preference.
            owners = [next((r for r in candidate.rooms if r.id == rid), None) for rid in opening.rooms]
            if all(r and r.type in {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM} for r in owners):
                continue
        owner_rooms = [room_by_id[room_id] for room_id in opening.rooms]
        measured_opening = opening_by_id.get(opening.id)
        clearances = ([(run["start_clearance"], run["end_clearance"], line.length)
                       for run in measured_opening.wall_runs] if measured_opening else
                      [_opening_clearance(opening, line, shapes[item.id]) for item in owner_rooms])
        if any(clearance is None for clearance in clearances) or len(clearances) != len(owner_rooms):
            incomplete.append(opening.id)
            continue
        kind = opening.kind.value
        if kind == "window":
            setting = "bathroom_window" if any(item.type in {RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM} for item in owner_rooms) else "window"
        elif kind == "passage":
            setting = "passage"
        elif opening.role.value == "main_entrance":
            setting = "main_entrance"
        elif opening.role.value == "secondary_entrance":
            setting = "secondary_entrance"
        elif any(item.type in {RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM} for item in owner_rooms):
            setting = "bathroom_door"
        else:
            setting = "interior_door"
        preferred = cfg["preferred_end_clearance"][setting]
        resolved = resolve_opening_policy(opening, room_by_id, policy)
        if resolved is None:
            incomplete.append(opening.id)
            continue
        min_clearance = resolved["min_end_clearance"]
        owner_scores, owner_rows = [], []
        for owner, clearance in zip(owner_rooms, clearances, strict=True):
            left, right, width = clearance
            clearance_scores = [increasing(value, min_clearance, preferred) if preferred > min_clearance else 100.0 for value in (left, right)]
            remaining = measured_opening.owner_wall_measurements[owner_rooms.index(owner)] if measured_opening else None
            contiguous = remaining["longest_remaining_contiguous_segment"] if remaining else max(left, right)
            share = max(0.0, contiguous / max(width + left + right, _EPS))
            residual_score = increasing(share, cfg["zero_remaining_wall_share"], cfg["preferred_remaining_wall_share"])
            subweight = cfg["clearance_weight"] + cfg["remaining_wall_weight"]
            owner_score = (cfg["clearance_weight"] * (sum(clearance_scores) / 2) + cfg["remaining_wall_weight"] * residual_score) / subweight
            owner_scores.append(owner_score)
            owner_rows.append({"room_id": owner.id, "left_clearance": left, "right_clearance": right,
                               "remaining_contiguous_length": contiguous, "remaining_wall_share": share})
        score = sum(owner_scores) / len(owner_scores)
        share = min(row["remaining_wall_share"] for row in owner_rows)
        scores.append((score, 1.0))
        records.append({"opening_id": opening.id, "owner_measurements": owner_rows, "remaining_wall_share": share, "score": score})
        if preferred > min_clearance and any(min(item["left_clearance"], item["right_clearance"]) < preferred for item in owner_rows):
            opening_findings.append(_finding("OP-09", "OPENING_CLEARANCE_BELOW_PREFERENCE", "Opening end clearance is below the preferred distance.",
                                             (opening.id,), min(min(item["left_clearance"], item["right_clearance"]) for item in owner_rows), preferred, "project units"))
        if share < cfg["preferred_remaining_wall_share"]:
            opening_findings.append(_finding("OP-09", "OPENING_REMAINING_WALL_BELOW_PREFERENCE", "The remaining contiguous wall share is below preference.",
                                             (opening.id,), share, cfg["preferred_remaining_wall_share"], "ratio"))
    results.append(_disabled("OP-09") if not cfg["enabled"] else _blocked("OP-09", "One or more matched openings are missing owner-specific wall measurements.", {"openings": records, "incomplete_opening_ids": incomplete}) if incomplete else _result("OP-09", weighted_mean(scores), {"openings": records}, findings=opening_findings) if scores else _na("OP-09", "No valid supplied opening is applicable."))

    cfg = _rule_config(policy, "OP-10")
    pedestrian = [(o, line, owner) for o, line, owner in matched if o.kind.value in {"door", "passage"} and len(o.rooms) == 2] if cfg["enabled"] else []
    if not cfg["enabled"]:
        results.append(_disabled("OP-10"))
    elif pedestrian:
        grouped = {}
        for opening, _, _ in pedestrian:
            grouped.setdefault(tuple(sorted(opening.rooms)), []).append(opening)
        pairs = []
        for room_pair, openings in sorted(grouped.items()):
            ordered = sorted(openings, key=lambda item: item.id)
            pairs.append({"rooms": room_pair, "opening_ids": [item.id for item in ordered]})
        duplicates = [pair for pair in pairs if len(pair["opening_ids"]) > 1]
        edges = navigation.get("portal_edges", {}) if navigation else {}
        ambiguous, alternatives = [], []
        for pair in duplicates:
            signatures = [frozenset(frozenset(edge) for edge in edges.get(opening_id, ())) for opening_id in pair["opening_ids"]]
            if all(signatures) and len(set(signatures)) == len(signatures):
                alternatives.append(pair)
            else:
                ambiguous.append(pair)
        if ambiguous:
            results.append(_blocked("OP-10", "The available connectivity evidence does not establish whether these openings are useful alternatives.", {"valid_interior_opening_count": len(pedestrian), "ambiguous_room_pairs": ambiguous, "alternative_room_pairs": alternatives}))
        else:
            results.append(_result("OP-10", 100.0, {"valid_interior_opening_count": len(pedestrian), "redundant_opening_count": 0, "redundant_share": 0.0, "room_pairs": pairs, "alternative_room_pairs": alternatives}))
    else:
        results.append(_na("OP-10", "No valid interior pedestrian opening is present.", {"valid_interior_openings": []}))

    cfg = _rule_config(policy, "OP-11")
    public = {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM}
    candidates = []
    for opening, line, _ in (matched if cfg["enabled"] else ()):
        if opening.kind.value != "passage" or len(opening.rooms) != 2:
            continue
        owner_types = [next((r.type for r in candidate.rooms if r.id == room_id), None) for room_id in opening.rooms]
        if all(kind in public for kind in owner_types):
            candidates.append((opening, line.length))
    if not cfg["enabled"]:
        results.append(_disabled("OP-11"))
    elif candidates:
        scores = [increasing(width, cfg["zero_passage_width"], cfg["preferred_passage_width"]) for _, width in candidates]
        results.append(_result("OP-11", weighted_mean([(score, 1) for score in scores]), {"passages": [{"opening_id": o.id, "width": width} for o, width in candidates], "unit": "project units"}))
    else:
        results.append(_na("OP-11", "No valid supplied passage joins two communal rooms."))

    cfg = _rule_config(policy, "OP-12")
    main = [(o, line) for o, line, _ in matched if o.role.value == "main_entrance" and len(o.rooms) == 1] if cfg["enabled"] else []
    if not cfg["enabled"]:
        results.append(_disabled("OP-12"))
    elif len(main) != 1:
        results.append(_blocked("OP-12", "A unique geometrically matched main entrance is required to assess approach convenience.", {"matched_main_entrances": [o.id for o, _ in main]}))
    else:
        opening, line = main[0]
        # Main entry is fully rewarded only when it is on the actual front silhouette.
        aligned = _approach_aligned(opening, line, footprint, front)
        _, front_edge = _front_projection(footprint, front)
        dx, dy = _FRONT[front]
        midpoint = line.interpolate(0.5, normalized=True)
        setback = max(0.0, front_edge - (midpoint.x * dx + midpoint.y * dy))
        score = 100.0 if aligned else min(cfg["non_approach_cap"], decreasing(setback, cfg["preferred_main_setback"], cfg["zero_main_setback"]))
        results.append(_result("OP-12", score, {"main_entrance_id": opening.id, "front_aligned": aligned,
                                                   "front_setback": setback, "positioning_score": score}))
    return results


def evaluate(candidate: Candidate, requirements: Requirements, policy: Policy, *, matched_ids=None, navigation=None, exposure_analysis=None, opening_analysis=None, shapes=None, footprint=None) -> tuple[RuleResult, ...]:
    """Return EX/PL/OP quality outcomes in stable rule order."""
    if requirements.front not in _FRONT:
        return tuple(_blocked(rule_id, "Trusted front orientation is unsupported.") for rule_id in ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"))
    try:
        all_ids = ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12")
        if all(not _rule_config(policy, rule_id)["enabled"] for rule_id in all_ids):
            return tuple(_disabled(rule_id) for rule_id in all_ids)
        if not candidate.rooms:
            return (
                _na("EX-03", "No configured room is present."),
                _na("PL-01", "No configured room is present."),
                _na("PL-02", "No kitchen is present."),
                _na("EX-04", "No configured bathroom type is present."),
                _na("EX-05", "No configured dining type is present."),
                _na("EX-06", "No configured entrance role is present."),
                _na("OP-08", "No room type with a configured window preference is present."),
                _na("OP-09", "No valid supplied opening is present."),
                _na("OP-10", "No valid interior pedestrian opening is present."),
                _na("OP-11", "No valid communal passage is present."),
                _blocked("OP-12", "A unique geometrically matched main entrance is required to assess approach convenience."),
            )
        if shapes is None:
            shapes = {room.id: _shape(room) for room in candidate.rooms}
        if any(shape.is_empty or not shape.is_valid or shape.area <= _EPS for shape in shapes.values()):
            return tuple(_blocked(rule_id, "Candidate geometry is invalid for quality analysis.") for rule_id in ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"))
        if footprint is None:
            footprint = unary_union(tuple(shapes.values()))
        if footprint.is_empty or not footprint.is_valid:
            return tuple(_blocked(rule_id, "Building footprint union is unavailable.") for rule_id in ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"))
        if exposure_analysis is None:
            from ..spatial_analysis.exposure import analyze_exposure
            exposure_analysis = analyze_exposure(shapes, footprint, requirements.front)
        if matched_ids is None:
            matched_ids = {opening.id for opening, _, _ in _matched_openings(candidate, shapes, footprint, None)}
        placements = _placement_rules(candidate, requirements, policy, shapes, footprint, exposure_analysis)
        service_placement = _service_entrance_placement(candidate, policy, shapes, footprint,
                                                        requirements.front, matched_ids)
        openings = _opening_rules(candidate, policy, shapes, footprint, requirements.front, matched_ids,
                                  navigation, opening_analysis, exposure_analysis)
        result = tuple(placements + [service_placement] + openings)
        expected = ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12")
        if tuple(rule.rule_id for rule in result) != expected:
            raise RuntimeError("quality rule order or coverage mismatch")
        return result
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        return tuple(RuleResult(rule_id, "error", reason=f"Quality measurement error: {exc}", applicability="unknown") for rule_id in ("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06", "OP-08", "OP-09", "OP-10", "OP-11", "OP-12"))
