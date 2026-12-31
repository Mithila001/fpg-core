"""Deterministic mandatory evaluator over trusted requirements and submitted geometry."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from .contracts import validate_candidate
from .domain import (
    Candidate,
    EvaluationResult,
    ExecutionOptions,
    Finding,
    Policy,
    Provenance,
    Requirements,
    RoomType,
    RuleResult,
    fingerprint,
    freeze,
)
from .policy import validate_requirements

MANDATORY = (
    "CT-01", "IN-01", "IN-02", "IN-03", "GE-01", "GE-02", "GE-03", "GE-04", "GE-05",
    "DM-01", "DM-02", "DM-03", "DM-04", "FP-01", "FP-02", "UT-01", "EX-01", "EX-02",
    "OP-01", "OP-02", "OP-03", "OP-04", "OP-05", "OP-06", "OP-07", "CI-01", "CI-02",
    "CI-03", "CI-04", "CI-05",
)
OWNER = {
    **dict.fromkeys(("CT-01",), "contracts"),
    **dict.fromkeys(("IN-01", "IN-02", "IN-03"), "inventory"),
    **dict.fromkeys(("GE-01", "GE-02", "GE-03", "GE-04", "GE-05", "FP-01", "FP-02", "UT-01", "EX-01", "EX-02"), "spatial_analysis"),
    **dict.fromkeys(("DM-01", "DM-02", "DM-03", "DM-04"), "room_dimensions"),
    **dict.fromkeys(("OP-01", "OP-02", "OP-03", "OP-04", "OP-05", "OP-06", "OP-07"), "openings"),
    **dict.fromkeys(("CI-01", "CI-02", "CI-03", "CI-04", "CI-05"), "circulation"),
}
assert set(OWNER) == set(MANDATORY)


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    id: str
    evaluator_id: str
    mandatory: bool = True


RULE_REGISTRY = {rule_id: RuleDefinition(rule_id, OWNER[rule_id]) for rule_id in MANDATORY}
assert tuple(RULE_REGISTRY) == MANDATORY


def _shape(polygon):
    return Polygon([(float(point.x), float(point.y)) for point in polygon.vertices])


def _finding(rule_id, code, message, subjects=(), actual=None, expected=None, units=None, evidence=None):
    return Finding(rule_id, code, message, tuple(subjects), freeze(actual), freeze(expected), units, freeze(evidence))


def _rr(rule_id, failures=(), *, status=None, measurements=None, reason=None):
    failures = tuple(failures)
    return RuleResult(rule_id, status or ("fail" if failures else "pass"), failures, freeze(measurements), reason)


def _grid_rectangle(region, width, height=None, *, work_limit=150_000):
    """Exhaustive vertex-aligned rectangle witness for simple orthogonal polygons."""
    if height is None:
        height = width
    xs = sorted({x for x, _ in region.exterior.coords[:-1]})
    ys = sorted({y for _, y in region.exterior.coords[:-1]})
    if len(xs) * len(xs) * len(ys) * len(ys) > work_limit:
        return None, False
    # Every maximal contained rectangle in an orthogonal polygon can be translated
    # until each side meets a polygon edge; these coordinates enumerate those sides.
    for x0 in xs:
        for x1 in xs:
            if x1 - x0 + 1e-9 < width:
                continue
            for y0 in ys:
                for y1 in ys:
                    if y1 - y0 + 1e-9 < height:
                        continue
                    candidate = box(x0, y0, x1, y1)
                    if region.covers(candidate):
                        return (x0, y0, x1, y1), True
    return None, True


def _room_shapes(candidate):
    return {room.id: _shape(room.polygon) for room in candidate.rooms}


def _segments(poly):
    coords = list(poly.exterior.coords)
    return [LineString([coords[i], coords[i + 1]]) for i in range(len(coords) - 1)]


def _external_spans(room_id, shapes):
    own = shapes[room_id]
    shared = [own.boundary.intersection(other.boundary) for key, other in shapes.items() if key != room_id]
    result = own.boundary
    if shared:
        result = result.difference(unary_union(shared))
    return result


def _linear_length(geometry):
    if geometry.is_empty:
        return 0.0
    if geometry.geom_type == "LineString":
        return geometry.length
    if geometry.geom_type == "MultiLineString" or geometry.geom_type == "GeometryCollection":
        return sum(_linear_length(part) for part in geometry.geoms)
    return 0.0


def _recess_result(footprint, policy):
    if footprint.is_empty or footprint.geom_type != "Polygon":
        return _rr("FP-02", status="undetermined", reason="recess analysis requires one valid polygon footprint")
    envelope = box(*footprint.bounds)
    remainder = envelope.difference(footprint)
    components = list(remainder.geoms) if remainder.geom_type == "MultiPolygon" else ([] if remainder.is_empty else [remainder])
    if not components:
        return _rr("FP-02", status="not_applicable", measurements={"pockets": ()})
    minimum = policy.data["rules"]["inward_recess"]["min_width"]
    max_ratio = policy.data["rules"]["inward_recess"]["max_depth_to_width"]
    failures = []
    measured = []
    for index, pocket in enumerate(components):
        if pocket.geom_type != "Polygon" or not pocket.is_valid:
            return _rr("FP-02", status="undetermined", reason="pocket decomposition produced unsupported geometry")
        shared = pocket.boundary.intersection(envelope.boundary)
        spans = list(shared.geoms) if shared.geom_type == "MultiLineString" else ([shared] if shared.geom_type == "LineString" else [])
        x0, y0, x1, y1 = envelope.bounds
        sides = set()
        for span in spans:
            sx0, sy0, sx1, sy1 = span.bounds
            if abs(sy0 - y0) < 1e-8 and abs(sy1 - y0) < 1e-8:
                sides.add("south")
            if abs(sy0 - y1) < 1e-8 and abs(sy1 - y1) < 1e-8:
                sides.add("north")
            if abs(sx0 - x0) < 1e-8 and abs(sx1 - x0) < 1e-8:
                sides.add("west")
            if abs(sx0 - x1) < 1e-8 and abs(sx1 - x1) < 1e-8:
                sides.add("east")
        # A corner subtraction is an ordinary exterior offset; a pocket has one
        # straight mouth and is measurable with this exact rectangular model.
        if len(sides) >= 2:
            continue
        if len(sides) != 1 or len(spans) != 1 or not pocket.equals(box(*pocket.bounds)):
            return _rr("FP-02", status="undetermined", reason="recess mouth or section is not a single rectangular pocket")
        mouth = spans[0].length
        depth = pocket.area / mouth if mouth else float("inf")
        measured.append({"index": index, "mouth_width": mouth, "depth": depth})
        if mouth + 1e-8 < minimum:
            failures.append(_finding("FP-02", "RECESS_MOUTH_TOO_NARROW", "Inward recess mouth is narrower than policy permits.", (), mouth, minimum, "project units", {"pocket": index}))
        elif depth / mouth > max_ratio + 1e-8:
            failures.append(_finding("FP-02", "RECESS_TOO_DEEP", "Inward recess depth exceeds its permitted mouth-width ratio.", (), depth / mouth, max_ratio, "ratio", {"pocket": index, "depth": depth, "mouth_width": mouth}))
    return _rr("FP-02", failures, status="not_applicable" if not measured else None, measurements={"pockets": tuple(measured)})


def _evaluate_inventory(candidate: Candidate, req: Requirements):
    results = []
    expected = {item.id: item for item in req.rooms}
    actual = {room.id: room for room in candidate.rooms}
    missing = sorted(set(expected) - set(actual))
    extra = sorted(room_id for room_id in set(actual) - set(expected) if actual[room_id].type != RoomType.HALLWAY)
    wrong = sorted(key for key in set(expected) & set(actual) if expected[key].type != actual[key].type)
    failures = []
    if missing or extra or wrong:
        failures.append(_finding("IN-01", "ROOM_INVENTORY_MISMATCH", "Candidate rooms do not match trusted requested identities and types.", tuple(missing + extra + wrong), {"missing": missing, "extra": extra, "wrong_type": wrong}, "exact requested inventory"))
    results.append(_rr("IN-01", failures))
    failures = []
    known = set(actual)
    for room in candidate.rooms:
        if room.attached_to is not None and (room.attached_to not in known or room.attached_to == room.id):
            failures.append(_finding("IN-02", "INVALID_ROOM_REFERENCE", "Room association is unresolved or self-referential.", (room.id, room.attached_to)))
    for opening in candidate.openings:
        if len(set(opening.rooms)) != len(opening.rooms) or any(owner not in known for owner in opening.rooms):
            failures.append(_finding("IN-02", "INVALID_OPENING_REFERENCE", "Opening owners must be distinct existing rooms.", (opening.id, *opening.rooms)))
    results.append(_rr("IN-02", failures))
    failures = []
    by_room = {room.id: room for room in candidate.rooms}
    ensuites = [room for room in candidate.rooms if room.type == RoomType.ATTACHED_BATHROOM]
    counts = {}
    for bathroom in ensuites:
        owner = bathroom.attached_to
        if owner is None or owner not in by_room or by_room[owner].type != RoomType.BEDROOM:
            failures.append(_finding("IN-03", "ENSUITE_OWNER_INVALID", "Attached bathroom must name one existing bedroom owner.", (bathroom.id, owner) if owner else (bathroom.id,)))
        else:
            counts[owner] = counts.get(owner, 0) + 1
    for owner, count in counts.items():
        if count > 1:
            failures.append(_finding("IN-03", "TOO_MANY_ENSUITES", "A bedroom has more than one attached bathroom.", (owner,), count, 1, "rooms"))
    for requested in req.rooms:
        room = by_room.get(requested.id)
        if room and requested.attached_to is not None and room.attached_to != requested.attached_to:
            failures.append(_finding("IN-03", "ENSUITE_ASSOCIATION_MISMATCH", "Candidate does not preserve trusted bathroom ownership.", (room.id, requested.attached_to, room.attached_to)))
    results.append(_rr("IN-03", failures))
    return results


def _evaluate_geometry(candidate: Candidate, req: Requirements, shapes, policy):
    results = []
    area_uncertainty = policy.data["numeric"]["area_uncertainty"]
    buildable = _shape(req.buildable)
    valid = {key: shape for key, shape in shapes.items() if shape.is_valid and shape.area > 0 and len(shape.exterior.coords) >= 5}
    failures = []
    for room in candidate.rooms:
        poly = shapes[room.id]
        coords = list(poly.exterior.coords)
        simple = poly.is_valid and not poly.is_empty and poly.area > 0 and len(set(coords[:-1])) >= 4
        orthogonal = all(abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9 for a, b in zip(coords, coords[1:], strict=False))
        if not simple or not orthogonal or poly.interiors:
            failures.append(_finding("GE-01", "ROOM_POLYGON_UNSUPPORTED", "Room must be one simple, positive-area, hole-free rectilinear polygon.", (room.id,), {"valid": poly.is_valid, "area": poly.area, "rectilinear": orthogonal}, "simple orthogonal polygon", "project units²"))
    results.append(_rr("GE-01", failures))
    failures = []
    uncertain = []
    for room_id, poly in valid.items():
        outside = poly.difference(buildable).area
        if outside > area_uncertainty:
            failures.append(_finding("GE-02", "ROOM_OUTSIDE_BUILDABLE", "Room area extends outside the trusted buildable polygon.", (room_id,), outside, 0, "project units²"))
        elif outside > 0:
            uncertain.append(room_id)
    for opening in candidate.openings:
        line = LineString([(float(p.x), float(p.y)) for p in opening.segment])
        outside = line.difference(buildable).length
        if outside > policy.data["numeric"]["distance_uncertainty"]:
            failures.append(_finding("GE-02", "OPENING_OUTSIDE_BUILDABLE", "Opening extends outside the trusted buildable polygon.", (opening.id,), outside, 0, "project units"))
        elif outside > 0:
            uncertain.append(opening.id)
    results.append(_rr("GE-02", failures, status="undetermined" if uncertain and not failures else None,
                       reason="containment is within numeric uncertainty" if uncertain and not failures else None,
                       measurements={"uncertain_subjects": tuple(sorted(uncertain))}))
    failures = []
    uncertain = []
    ids = sorted(valid)
    for i, left in enumerate(ids):
        for right in ids[i + 1:]:
            overlap = valid[left].intersection(valid[right]).area
            if overlap > area_uncertainty:
                failures.append(_finding("GE-03", "ROOM_INTERIOR_OVERLAP", "Room interiors overlap.", (left, right), overlap, 0, "project units²"))
            elif overlap > 0:
                uncertain.extend((left, right))
    results.append(_rr("GE-03", failures, status="undetermined" if uncertain and not failures else None,
                       reason="interior overlap is within numeric uncertainty" if uncertain and not failures else None,
                       measurements={"uncertain_subjects": tuple(sorted(set(uncertain)))}))
    failures = []
    graph = {key: set() for key in valid}
    for i, left in enumerate(ids):
        for right in ids[i + 1:]:
            if _linear_length(valid[left].boundary.intersection(valid[right].boundary)) > 1e-8:
                graph[left].add(right)
                graph[right].add(left)
    components = []
    remaining = set(graph)
    while remaining:
        root = min(remaining)
        found = {root}
        queue = [root]
        while queue:
            for nxt in graph[queue.pop()]:
                if nxt not in found:
                    found.add(nxt)
                    queue.append(nxt)
        remaining -= found
        components.append(sorted(found))
    if len(components) > 1:
        failures.append(_finding("GE-04", "DISCONNECTED_OCCUPIED_COMPONENTS", "Occupied rooms do not form one positive-length boundary-connected component.", tuple(room for part in components for room in part), len(components), 1, "components"))
    results.append(_rr("GE-04", failures, measurements={"components": components}))
    failures = []
    for room_id, poly in valid.items():
        for other_id, other in valid.items():
            if other_id <= room_id:
                continue
            shared = poly.boundary.intersection(other.boundary)
            if shared.geom_type == "Point" or shared.length <= 1e-8:
                continue
            # Shared boundaries are unambiguous only when owners have disjoint interiors.
            if poly.intersection(other).area > 1e-8:
                failures.append(_finding("GE-05", "AMBIGUOUS_WALL_OWNERSHIP", "Shared wall ownership is ambiguous because the room interiors overlap.", (room_id, other_id)))
    results.append(_rr("GE-05", failures))
    return results, valid, buildable, graph


def _mandatory_room_sizes(candidate, req, policy, valid):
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
        for room in candidate.rooms:
            if room.id not in valid:
                continue
            config = size_policy.get(room.type.value, {})
            if rule == "DM-02" and room.type.value in {"bedroom", "bathroom", "attached_bathroom", "living_room", "kitchen", "dining_room"}:
                minimum = config.get("min_usable_width")
                if minimum:
                    witness, complete = _grid_rectangle(valid[room.id], minimum)
                    measurements[room.id] = witness
                    if not complete:
                        blocked.append(room.id)
                    elif witness is None:
                        rule_failures.append(_finding(rule, "NO_USABLE_PRIMARY_REGION", "No contained primary rectangle meets the trusted minimum dimensions.", (room.id,), None, {"width": minimum, "length": minimum}, "project units"))
            if rule == "DM-03" and room.type == RoomType.GARAGE:
                width, length = config.get("min_usable_width", 24), config.get("min_usable_length", 48)
                witness, complete = _grid_rectangle(valid[room.id], width, length)
                if witness is None and complete:
                    witness, complete = _grid_rectangle(valid[room.id], length, width)
                measurements[room.id] = witness
                if not complete:
                    blocked.append(room.id)
                elif witness is None:
                    rule_failures.append(_finding(rule, "GARAGE_REGION_TOO_SMALL", "Garage lacks a contained vehicle-sized region.", (room.id,), None, {"width": width, "length": length}, "project units"))
            if rule == "DM-04" and room.type == RoomType.VERANDA:
                depth = config.get("min_usable_depth", 15)
                witness, complete = _grid_rectangle(valid[room.id], depth)
                measurements[room.id] = witness
                if not complete:
                    blocked.append(room.id)
                elif witness is None:
                    rule_failures.append(_finding(rule, "VERANDA_REGION_TOO_SMALL", "Veranda lacks a connected usable region with the required depth and width.", (room.id,), None, {"depth": depth, "width": depth}, "project units"))
            if rule == "DM-04" and room.type == RoomType.HALLWAY:
                minimum = config.get("min_clear_width", 10)
                witness, complete = _grid_rectangle(valid[room.id], minimum)
                measurements[room.id] = witness
                if not complete:
                    blocked.append(room.id)
                elif witness is None:
                    rule_failures.append(_finding(rule, "HALLWAY_CLEARANCE_TOO_NARROW", "Hallway lacks continuous minimum clear width.", (room.id,), None, minimum, "project units"))
        results.append(_rr(rule, rule_failures, status="undetermined" if blocked and not rule_failures else None, measurements=measurements, reason="bounded rectangle search limit reached" if blocked and not rule_failures else None))
    return results


def _opening_checks(candidate, req, policy, valid):
    results = []
    shapes = valid
    room_by_id = {room.id: room for room in candidate.rooms}
    private_types = set(policy.data["openings"]["privacy"]["closable_interface_types"])
    matched = {}
    failures = []
    for opening in candidate.openings:
        is_window = opening.kind.value == "window"
        expected_owners = 1 if len(opening.rooms) == 1 else 2
        if opening.role.value == "connection" and (is_window or expected_owners != 2):
            failures.append(_finding("OP-01", "OPENING_ROLE_KIND_MISMATCH", "A room connection must be a non-window opening with two room owners.", (opening.id,)))
        veranda_daylight = (opening.role.value == "daylight" and is_window and len(opening.rooms) == 2
                            and {room_by_id.get(owner).type for owner in opening.rooms if owner in room_by_id}
                            == {RoomType.LIVING_ROOM, RoomType.VERANDA}
                            and policy.data["openings"]["daylight"].get("allow_living_veranda_interface", False))
        if opening.role.value in {"main_entrance", "secondary_entrance", "daylight", "vehicle_access"} and expected_owners != 1 and not veranda_daylight:
            failures.append(_finding("OP-01", "EXTERIOR_OPENING_OWNER_COUNT", "An exterior opening role must have one real room owner.", (opening.id,)))
        if opening.role.value == "daylight" and not is_window:
            failures.append(_finding("OP-01", "DAYLIGHT_MUST_BE_WINDOW", "Daylight openings must be windows.", (opening.id,)))
        if opening.role.value == "secondary_entrance" and opening.kind.value != "door":
            failures.append(_finding("OP-01", "SECONDARY_ENTRANCE_MUST_BE_DOOR", "Secondary entrances must be closable doors.", (opening.id,)))
        if opening.role.value in {"main_entrance", "vehicle_access"} and opening.kind.value not in {"door", "passage"}:
            failures.append(_finding("OP-01", "ENTRANCE_KIND_INVALID", "Entrance and vehicle-access roles require a door or passage.", (opening.id,)))
        if opening.role.value == "vehicle_access" and opening.rooms and room_by_id.get(opening.rooms[0]) and room_by_id[opening.rooms[0]].type != RoomType.GARAGE:
            failures.append(_finding("OP-01", "VEHICLE_ACCESS_NOT_GARAGE", "Vehicle access must be owned by a garage.", (opening.id, *opening.rooms)))
    results.append(_rr("OP-01", failures))
    failures = []
    for opening in candidate.openings:
        line = LineString([(float(p.x), float(p.y)) for p in opening.segment])
        if line.length <= 0 or (abs(line.coords[0][0] - line.coords[-1][0]) > 1e-8 and abs(line.coords[0][1] - line.coords[-1][1]) > 1e-8):
            failures.append(_finding("OP-02", "OPENING_NOT_STRAIGHT_AXIS_ALIGNED", "Opening segment must be a positive axis-aligned interval.", (opening.id,), line.length, "positive axis-aligned span", "project units"))
            continue
        if any(owner not in shapes or not shapes[owner].boundary.buffer(1e-8).covers(line) for owner in opening.rooms):
            failures.append(_finding("OP-02", "OPENING_NOT_ON_OWNER_WALL", "Opening segment is not fully on every declared owner boundary.", (opening.id, *opening.rooms), line.length, "matching wall span", "project units"))
            continue
        if len(opening.rooms) == 2:
            if not shapes[opening.rooms[0]].boundary.intersection(shapes[opening.rooms[1]].boundary).buffer(1e-8).covers(line):
                failures.append(_finding("OP-02", "OPENING_NOT_ON_SHARED_WALL", "Interior opening is not on the independently derived shared wall.", (opening.id, *opening.rooms)))
            else:
                matched[opening.id] = True
        else:
            owner = opening.rooms[0]
            if _external_spans(owner, shapes).buffer(1e-8).covers(line):
                matched[opening.id] = True
            else:
                failures.append(_finding("OP-02", "OPENING_NOT_ON_EXTERIOR_WALL", "One-owner opening is not on an independently derived exterior wall span.", (opening.id, owner)))
    results.append(_rr("OP-02", failures))
    failures = []
    for opening in candidate.openings:
        width = LineString([(float(p.x), float(p.y)) for p in opening.segment]).length
        role = opening.role.value
        table = policy.data["openings"].get(role if role in policy.data["openings"] else "interior_door", {})
        minimum = table.get("min_width", 8)
        maximum = table.get("max_width")
        end = table.get("min_end_clearance", 1)
        if opening.kind.value == "window":
            table = policy.data["openings"]["window"]
            room_type = room_by_id.get(opening.rooms[0]).type.value if opening.rooms and opening.rooms[0] in room_by_id else ""
            specific = table.get(room_type, {})
            minimum, maximum, end = specific.get("min_width", table.get("min_width", 8)), table.get("max_width"), specific.get("min_end_clearance", table.get("min_end_clearance", 1))
        if width + 1e-8 < minimum or (maximum is not None and width - 1e-8 > maximum):
            failures.append(_finding("OP-03", "OPENING_WIDTH_OUT_OF_RANGE", "Opening width is outside trusted policy limits.", (opening.id,), width, {"min": minimum, "max": maximum}, "project units"))
        if opening.id in matched:
            wall = LineString([(float(p.x), float(p.y)) for p in opening.segment])
            limits = []
            for owner in opening.rooms:
                for span in _segments(shapes[owner]):
                    if span.buffer(1e-8).covers(wall):
                        limits.append(span.length - width)
            if limits and min(limits) / 2 + 1e-8 < end:
                failures.append(_finding("OP-03", "OPENING_END_CLEARANCE_TOO_SMALL", "Opening lacks required wall-end clearance.", (opening.id,), min(limits) / 2, end, "project units"))
    results.append(_rr("OP-03", failures))
    failures = []
    uncertain = []
    for i, left in enumerate(candidate.openings):
        a = LineString([(float(p.x), float(p.y)) for p in left.segment])
        for right in candidate.openings[i + 1:]:
            b = LineString([(float(p.x), float(p.y)) for p in right.segment])
            if a.intersection(b).length > 1e-8 or a.intersects(b) and a.distance(b) <= 1e-8:
                failures.append(_finding("OP-04", "OPENINGS_OVERLAP", "Opening intervals overlap or touch at an ambiguous endpoint.", (left.id, right.id)))
            elif left.kind.value == right.kind.value == "window" and set(left.rooms) == set(right.rooms):
                minimum = policy.data["openings"]["spacing"].get("window_spacing_min", 0)
                if a.distance(b) + 1e-8 < minimum:
                    grouped = policy.data["openings"]["spacing"].get("allow_grouped_window_spacing_exception", False)
                    finding = _finding("OP-04", "WINDOW_SPACING_TOO_SMALL" if not grouped else "WINDOW_GROUPING_UNSPECIFIED",
                                       "Windows on the same room lack required spacing." if not grouped else "Policy permits grouped windows, but the candidate contract does not identify window groups.",
                                       (left.id, right.id), a.distance(b), minimum, "project units")
                    (uncertain if grouped else failures).append(finding)
    results.append(_rr("OP-04", failures + uncertain,
                       status="undetermined" if uncertain and not failures else None,
                       reason="window grouping exception cannot be established from candidate data" if uncertain and not failures else None))
    failures = []
    for opening in candidate.openings:
        if opening.role.value == "connection" and opening.kind.value == "window":
            failures.append(_finding("OP-05", "WINDOW_CANNOT_CONNECT_ROOMS", "A window cannot be a traversable connection.", (opening.id,)))
        if len(opening.rooms) == 2 and any(room_by_id.get(owner) and room_by_id[owner].type.value in private_types for owner in opening.rooms):
            if opening.kind.value != "door":
                failures.append(_finding("OP-05", "PRIVATE_INTERFACE_REQUIRES_CLOSABLE_DOOR", "Interfaces involving a privacy-sensitive room require a closable door.", (opening.id, *opening.rooms)))
        if len(opening.rooms) == 2 and any(room_by_id.get(owner) and room_by_id[owner].type == RoomType.ATTACHED_BATHROOM for owner in opening.rooms):
            ensuite = next((room_by_id[owner] for owner in opening.rooms if room_by_id[owner].type == RoomType.ATTACHED_BATHROOM), None)
            other = next((owner for owner in opening.rooms if owner != ensuite.id), None) if ensuite else None
            if other != (ensuite.attached_to if ensuite else None):
                failures.append(_finding("OP-05", "ENSUITE_CONNECTED_TO_NONOWNER", "An attached bathroom may connect only to its trusted owner bedroom.", (opening.id, *opening.rooms)))
            if opening.kind.value != "door":
                failures.append(_finding("OP-05", "ENSUITE_REQUIRES_CLOSABLE_DOOR", "Attached bathroom owner access must be closable.", (opening.id, *opening.rooms)))
    results.append(_rr("OP-05", failures))
    main = [opening for opening in candidate.openings if opening.role.value == "main_entrance"]
    failures = []
    if len(main) != 1:
        failures.append(_finding("OP-06", "MAIN_ENTRANCE_COUNT", "Exactly one designated main entrance is required.", tuple(item.id for item in main), len(main), 1, "openings"))
    elif main[0].rooms:
        owner = room_by_id.get(main[0].rooms[0])
        if owner is None or owner.type not in {RoomType.LIVING_ROOM, RoomType.VERANDA, RoomType.KITCHEN, RoomType.DINING_ROOM}:
            failures.append(_finding("OP-06", "MAIN_ENTRANCE_OWNER_NOT_PUBLIC", "Main entrance must open into a public or semi-outdoor room.", (main[0].id, *main[0].rooms)))
    results.append(_rr("OP-06", failures))
    failures = []
    present = {(opening.role.value, owner) for opening in candidate.openings for owner in opening.rooms}
    for role, room_id in req.required_openings:
        if (role, room_id) not in present:
            failures.append(_finding("OP-07", "REQUIRED_OPENING_MISSING", "A trusted required opening is missing.", (room_id,), None, role))
    if any(room.type == RoomType.GARAGE for room in candidate.rooms) and not any(opening.role.value == "vehicle_access" for opening in candidate.openings):
        failures.append(_finding("OP-07", "GARAGE_VEHICLE_ACCESS_MISSING", "A requested garage requires an explicit vehicle-access opening.", tuple(room.id for room in candidate.rooms if room.type == RoomType.GARAGE)))
    results.append(_rr("OP-07", failures))
    return results, matched


def _routing_checks(candidate, req, policy, valid, matched):
    """Portal routing uses actual validated openings and square-body eroded room regions."""
    safe = {}
    for room_id, shape in valid.items():
        eroded = shape.buffer(-3, join_style="mitre")
        parts = list(eroded.geoms) if eroded.geom_type == "MultiPolygon" else ([eroded] if not eroded.is_empty else [])
        safe[room_id] = [part for part in parts if part.area > 1e-8]
    nodes = {(room_id, index) for room_id, parts in safe.items() for index, _ in enumerate(parts)}
    graph = {node: set() for node in nodes}
    for opening in candidate.openings:
        if opening.id not in matched or opening.kind.value == "window" or opening.role.value == "vehicle_access":
            continue
        if len(opening.rooms) != 2:
            continue
        p, q = opening.segment
        x0, y0, x1, y1 = float(p.x), float(p.y), float(q.x), float(q.y)
        midpoint = ((x0 + x1) / 2, (y0 + y1) / 2)
        # Doorway must admit the 6-unit square body. The centerline crosses the
        # nominal zero-thickness partition at the opening midpoint.
        if LineString([(x0, y0), (x1, y1)]).length < 6:
            continue
        a, b = opening.rooms
        for ia, pa in enumerate(safe.get(a, [])):
            for ib, pb in enumerate(safe.get(b, [])):
                if abs(x0 - x1) < 1e-8:
                    points = [(midpoint[0] - 3, midpoint[1]), (midpoint[0] + 3, midpoint[1])]
                else:
                    points = [(midpoint[0], midpoint[1] - 3), (midpoint[0], midpoint[1] + 3)]
                if ((pa.buffer(1e-8).covers(Point(points[0])) and pb.buffer(1e-8).covers(Point(points[1])))
                        or (pa.buffer(1e-8).covers(Point(points[1])) and pb.buffer(1e-8).covers(Point(points[0])))):
                    graph[(a, ia)].add((b, ib))
                    graph[(b, ib)].add((a, ia))
    main = next((opening for opening in candidate.openings if opening.role.value == "main_entrance" and opening.id in matched and opening.rooms), None)
    starts = set()
    if main and main.rooms:
        owner = main.rooms[0]
        p, q = main.segment
        midpoint = ((float(p.x) + float(q.x)) / 2, (float(p.y) + float(q.y)) / 2)
        if abs(float(p.x) - float(q.x)) < 1e-8:
            centers = [Point(midpoint[0] - 3, midpoint[1]), Point(midpoint[0] + 3, midpoint[1])]
        else:
            centers = [Point(midpoint[0], midpoint[1] - 3), Point(midpoint[0], midpoint[1] + 3)]
        for index, part in enumerate(safe.get(owner, [])):
            if any(part.buffer(1e-8).covers(center) for center in centers):
                starts.add((owner, index))
    results = []
    failures = []
    reachable = set(starts)
    queue = deque(starts)
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, ()):
            if nxt not in reachable:
                reachable.add(nxt)
                queue.append(nxt)
    for room in req.rooms:
        if room.type in {RoomType.VERANDA, RoomType.GARAGE}:
            continue
        targets = {(room.id, index) for index in range(len(safe.get(room.id, [])))}
        if targets and not targets & reachable:
            failures.append(_finding("CI-01", "REQUIRED_ROOM_UNREACHABLE", "No clearance-aware route through validated pedestrian portals reaches the required room.", (room.id, main.id if main else ""), None, "reachable from main entrance"))
        elif not targets:
            failures.append(_finding("CI-01", "NO_WALKABLE_PRIMARY_REGION", "Required room has no region that admits the modeled walking footprint.", (room.id,), None, "6-unit square footprint"))
    results.append(_rr("CI-01", failures))
    failures = []
    communal = [room.id for room in candidate.rooms if room.type in {RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM}]
    private_types = set(policy.data["rules"]["circulation"]["private_intermediate_types"])
    private = {room.id for room in candidate.rooms if room.type.value in private_types}
    entry_owner = main.rooms[0] if main and main.rooms else None
    targets = [room_id for room_id in communal if room_id != entry_owner]
    if starts and targets:
        # Restricted search removes private intermediate rooms; targets themselves remain allowed.
        permitted = set(graph) - {(rid, idx) for rid in private for idx in range(len(safe.get(rid, [])))}
        restricted = set(starts) & permitted
        todo = deque(restricted)
        seen = set(restricted)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt in permitted and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        if not any((rid, idx) in seen for rid in targets for idx in range(len(safe.get(rid, [])))):
            failures.append(_finding("CI-02", "NO_PRIVACY_COMPLIANT_COMMUNAL_ROUTE", "No route from the main entrance to another communal room avoids private intermediate rooms.", tuple(targets)))
    else:
        failures.append(_finding("CI-02", "COMMUNAL_ROUTE_UNPROVEN", "A usable entrance and communal destination could not both be established."))
    results.append(_rr("CI-02", failures))
    failures = []
    commons = [room.id for room in candidate.rooms if room.type == RoomType.BATHROOM]
    for room in candidate.rooms:
        if room.type != RoomType.BEDROOM:
            continue
        owned_ensuite = any(
            other.type == RoomType.ATTACHED_BATHROOM
            and other.attached_to == room.id
            and any(
                opening.role.value == "connection"
                and set(opening.rooms) == {room.id, other.id}
                and opening.id in matched
                for opening in candidate.openings
            )
            and any(
                (room.id, owner_index) in graph
                and (other.id, bath_index) in graph[(room.id, owner_index)]
                for owner_index in range(len(safe.get(room.id, [])))
                for bath_index in range(len(safe.get(other.id, [])))
            )
            for other in candidate.rooms
        )
        targets = commons
        if owned_ensuite:
            continue
        permitted = set(graph)
        forbidden = {item.id for item in candidate.rooms if item.type.value in private_types and item.id != room.id and item.id not in targets}
        permitted -= {(rid, idx) for rid in forbidden for idx in range(len(safe.get(rid, [])))}
        source_nodes = {(room.id, idx) for idx in range(len(safe.get(room.id, [])))} & permitted
        seen = set(source_nodes)
        todo = deque(source_nodes)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt in permitted and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        if not targets or not any((target, idx) in seen for target in targets for idx in range(len(safe.get(target, [])))):
            failures.append(_finding("CI-03", "BEDROOM_COMMON_BATH_UNREACHABLE", "Bedroom cannot reach an eligible common bathroom through actual portals.", (room.id, *targets)))
    if not commons:
        failures.append(_finding("CI-03", "NO_COMMON_BATHROOM", "No common bathroom is available."))
    results.append(_rr("CI-03", failures))
    failures = []
    kitchens = [room.id for room in candidate.rooms if room.type == RoomType.KITCHEN]
    dining = [room.id for room in candidate.rooms if room.type == RoomType.DINING_ROOM]
    for source in kitchens:
        source_nodes = {(source, idx) for idx in range(len(safe.get(source, [])))}
        seen = set(source_nodes)
        todo = deque(source_nodes)
        while todo:
            node = todo.popleft()
            for nxt in graph.get(node, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        for target in dining:
            if not any((target, idx) in seen for idx in range(len(safe.get(target, [])))):
                failures.append(_finding("CI-04", "KITCHEN_DINING_UNREACHABLE", "Kitchen and dining room lack a clearance-aware portal route.", (source, target)))
    results.append(_rr("CI-04", failures, status="not_applicable" if not kitchens or not dining else None))
    failures = []
    for room in candidate.rooms:
        if room.type == RoomType.HALLWAY and room.id in valid:
            minimum = policy.data["room_sizes"].get("hallway", {}).get("min_clear_width", 10)
            witness, complete = _grid_rectangle(valid[room.id], minimum)
            if not complete:
                results.append(_rr("CI-05", status="undetermined", reason="bounded hallway clearance search limit reached"))
                break
            if witness is None:
                failures.append(_finding("CI-05", "HALLWAY_CLEARANCE_TOO_NARROW", "Hallway does not provide the required continuous clear width.", (room.id,), None, minimum, "project units"))
    else:
        results.append(_rr("CI-05", failures))
    return results


def evaluate(candidate: Candidate, requirements: Requirements, *, policy: Policy, options: ExecutionOptions | None = None) -> EvaluationResult:
    """Evaluate typed, trusted inputs; candidate geometry is never modified."""
    options = options or ExecutionOptions()
    if options.detail_level not in {"detailed", "compact"}:
        raise ValueError("execution detail_level must be 'detailed' or 'compact'")
    validate_candidate(candidate)
    validate_requirements(requirements, policy)
    candidate = Candidate(
        tuple(sorted(candidate.rooms, key=lambda room: room.id)),
        tuple(sorted(candidate.openings, key=lambda opening: opening.id)),
    )
    requirements = replace(
        requirements,
        rooms=tuple(sorted(requirements.rooms, key=lambda room: room.id)),
        required_openings=tuple(sorted(requirements.required_openings)),
    )
    shapes = _room_shapes(candidate)
    inventory = _evaluate_inventory(candidate, requirements)
    geometry, valid, buildable, _ = _evaluate_geometry(candidate, requirements, shapes, policy)
    dimensions = _mandatory_room_sizes(candidate, requirements, policy, valid)
    openings, matched = _opening_checks(candidate, requirements, policy, valid)
    circulation = _routing_checks(candidate, requirements, policy, valid, matched)
    results = inventory + geometry + dimensions + openings + circulation
    by_id = {item.rule_id: item for item in results}
    by_id["CT-01"] = _rr("CT-01")
    # Trusted footprint limit is an actual mandatory policy, otherwise this rule is N/A.
    if requirements.max_occupied_area is None:
        by_id["UT-01"] = _rr("UT-01", status="not_applicable", measurements={"occupied_area": sum(poly.area for poly in valid.values())})
    else:
        occupied = unary_union(list(valid.values())).area if valid else 0
        maximum = float(requirements.max_occupied_area)
        uncertainty = policy.data["numeric"]["area_uncertainty"]
        if occupied > maximum + uncertainty:
            by_id["UT-01"] = _rr("UT-01", [_finding("UT-01", "OCCUPIED_AREA_LIMIT_EXCEEDED", "Occupied area exceeds the trusted requirement.", (), occupied, maximum, "project units²")], measurements={"occupied_area": occupied})
        elif occupied > maximum:
            by_id["UT-01"] = _rr("UT-01", [_finding("UT-01", "OCCUPIED_AREA_WITHIN_NUMERIC_UNCERTAINTY", "Occupied area is too close to the trusted limit to establish satisfaction.", (), occupied, maximum, "project units²")], status="undetermined", measurements={"occupied_area": occupied})
        else:
            by_id["UT-01"] = _rr("UT-01", measurements={"occupied_area": occupied})
    # Exposure is measured from actual exterior boundary spans, not the site's bounding box.
    failures = []
    front_failures = []
    req_by_id = {item.id: item for item in requirements.rooms}
    exposure_policy = policy.data["rules"]["exterior_exposure"]
    type_threshold = {
        "bedroom": exposure_policy["bedroom_min_length"],
        "kitchen": exposure_policy["kitchen_min_length"],
        "bathroom": exposure_policy["bathroom_min_length"],
        "attached_bathroom": exposure_policy["attached_bathroom_min_length"],
    }
    for room_id, room in req_by_id.items():
        if room_id not in valid or room.type.value not in type_threshold:
            continue
        ext = _external_spans(room_id, valid)
        length = _linear_length(ext)
        threshold = type_threshold[room.type.value]
        if length + 1e-8 < threshold:
            failures.append(_finding("EX-01", "EXTERIOR_EXPOSURE_TOO_SHORT", "Room lacks the minimum qualifying exterior wall span.", (room_id,), length, threshold, "project units"))
        minx, miny, maxx, maxy = unary_union(list(valid.values())).bounds
        front_segments = []
        for segment in _segments(valid[room_id]):
            if _linear_length(ext.intersection(segment)) <= 1e-8:
                continue
            x0, y0, x1, y1 = segment.bounds
            if requirements.front == "south" and abs(y0 - miny) < 1e-8 and abs(y1 - miny) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "north" and abs(y0 - maxy) < 1e-8 and abs(y1 - maxy) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "west" and abs(x0 - minx) < 1e-8 and abs(x1 - minx) < 1e-8:
                front_segments.append(segment)
            elif requirements.front == "east" and abs(x0 - maxx) < 1e-8 and abs(x1 - maxx) < 1e-8:
                front_segments.append(segment)
        if room.type.value in set(exposure_policy["front_prohibited_types"]) and sum(segment.length for segment in front_segments) > 1e-8:
            front_failures.append(_finding("EX-02", "BATHROOM_FRONT_EXPOSURE", "Bathroom has an exterior wall on the trusted front boundary.", (room_id,), sum(segment.length for segment in front_segments), 0, "project units"))
    by_id["EX-01"] = _rr("EX-01", failures)
    by_id["EX-02"] = _rr("EX-02", front_failures)
    footprint = unary_union(list(valid.values())) if valid else Polygon()
    by_id["FP-02"] = _recess_result(footprint, policy)
    # The union may be a MultiPolygon or a Polygon with interior rings.
    voids = 0.0
    if not footprint.is_empty:
        polygons = list(footprint.geoms) if footprint.geom_type == "MultiPolygon" else [footprint]
        voids = sum(Polygon(ring).area for polygon in polygons for ring in polygon.interiors)
    by_id["FP-01"] = _rr("FP-01", [_finding("FP-01", "ENCLOSED_UNALLOCATED_VOID", "Allocated footprint contains an enclosed unallocated void.", (), voids, 0, "project units²")] if voids > 1e-8 else (), measurements={"enclosed_void_area": voids})
    ordered = tuple(by_id[rule_id] for rule_id in MANDATORY)
    findings = tuple(finding for item in ordered for finding in item.findings)
    if any(item.status == "fail" for item in ordered):
        validity = "invalid"
    elif any(item.status in {"undetermined", "error", "blocked"} for item in ordered):
        validity = "undetermined"
    else:
        validity = "valid"
    measurements = {
        "room_areas": {key: shape.area for key, shape in sorted(valid.items())},
        "occupied_area": footprint.area if not footprint.is_empty else 0,
        "buildable_area": buildable.area,
        "utilization": footprint.intersection(buildable).area / buildable.area if buildable.area else None,
        "quality_score": None,
    }
    return EvaluationResult(
        validity,
        ordered,
        findings,
        freeze(measurements),
        policy.fingerprint,
        Provenance("1.0", fingerprint(candidate), fingerprint(requirements), policy.fingerprint),
    )
