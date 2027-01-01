"""Mandatory openings evaluation."""

from shapely.geometry import LineString
from ..domain import RoomType
from ..spatial_analysis.geometry import _external_spans
from ..spatial_analysis.openings import minimum_wall_end_clearance
from ..spatial_analysis.opening_geometry import resolve_opening_policy
from .common import _finding, _rr


def _opening_checks(candidate, req, policy, valid, *, stage="all", opening_analysis=None):
    if stage not in {"all", "foundational", "critical"}:
        raise ValueError("opening stage must be all, foundational, or critical")
    results = []
    shapes = valid
    room_by_id = {room.id: room for room in candidate.rooms}
    private_types = set(policy.data["openings"]["privacy"]["closable_interface_types"])
    matched = {}
    analyzed_by_id = opening_analysis.by_id() if opening_analysis else {}
    failures = []
    for opening in candidate.openings:
        is_window = opening.kind.value == "window"
        expected_owners = 1 if len(opening.rooms) == 1 else 2
        if opening.role.value == "connection" and (is_window or expected_owners != 2):
            failures.append(_finding("OP-01", "OPENING_ROLE_KIND_MISMATCH", "A room connection must be a non-window opening with two room owners.", (opening.id,)))
        veranda_daylight = (opening.role.value == "daylight" and is_window and len(opening.rooms) == 2
                            and {room_by_id.get(owner).type for owner in opening.rooms if owner in room_by_id}
                            == {RoomType.LIVING_ROOM, RoomType.VERANDA})
        if opening.role.value in {"main_entrance", "secondary_entrance", "daylight", "vehicle_access"} and expected_owners != 1 and not veranda_daylight:
            failures.append(_finding("OP-01", "EXTERIOR_OPENING_OWNER_COUNT", "An exterior opening role must have one real room owner.", (opening.id,)))
        if opening.role.value == "daylight" and not is_window:
            failures.append(_finding("OP-01", "DAYLIGHT_MUST_BE_WINDOW", "Daylight openings must be windows.", (opening.id,)))
        if opening.role.value == "secondary_entrance" and opening.kind.value != "door":
            failures.append(_finding("OP-01", "SECONDARY_ENTRANCE_MUST_BE_DOOR", "Secondary entrances must be closable doors.", (opening.id,)))
        if opening.role.value in {"main_entrance", "vehicle_access"} and opening.kind.value not in {"door", "passage"}:
            failures.append(_finding("OP-01", "ENTRANCE_KIND_INVALID", "Entrance and vehicle-access roles require a door or passage.", (opening.id,)))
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
    uncertain_clearance = []
    for opening in ([] if stage == "foundational" else candidate.openings):
        width = LineString([(float(p.x), float(p.y)) for p in opening.segment]).length
        table = resolve_opening_policy(opening, room_by_id, policy)
        if table is None:
            failures.append(_finding("OP-03", "OPENING_POLICY_UNSUPPORTED", "No trusted opening policy applies to this opening kind and role.", (opening.id,)))
            continue
        minimum = table["min_width"]
        maximum = table.get("max_width")
        end = table["min_end_clearance"]
        if width + 1e-8 < minimum or (maximum is not None and width - 1e-8 > maximum):
            failures.append(_finding("OP-03", "OPENING_WIDTH_OUT_OF_RANGE", "Opening width is outside trusted policy limits.", (opening.id,), width, {"min": minimum, "max": maximum}, "project units"))
        if opening.id in matched:
            wall = LineString([(float(p.x), float(p.y)) for p in opening.segment])
            measured = analyzed_by_id.get(opening.id)
            if measured:
                clearance, runs = measured.minimum_end_clearance, measured.wall_runs
                complete = measured.wall_measurement_complete
            else:
                clearance, runs = minimum_wall_end_clearance(
                    wall,
                    tuple((owner, shapes[owner]) for owner in opening.rooms),
                    float(policy.data["numeric"]["distance_uncertainty"]),
                )
                complete = len(runs) == len(opening.rooms)
            if not complete or clearance is None:
                uncertain_clearance.append(_finding("OP-03", "OPENING_OWNER_WALL_MEASUREMENT_INCOMPLETE", "A matched opening is missing a wall-end measurement for one or more owner sides.", (opening.id, *opening.rooms), evidence={"owner_wall_runs": runs}))
            elif clearance < end:
                failures.append(_finding("OP-03", "OPENING_END_CLEARANCE_TOO_SMALL", "Opening lacks required wall-end clearance.", (opening.id,), clearance, end, "project units", {"owner_wall_runs": runs}))
    if stage != "foundational":
        results.append(_rr("OP-03", failures + uncertain_clearance,
                           status="undetermined" if uncertain_clearance and not failures else "not_applicable" if not candidate.openings else None,
                           measurements={"analysis_complete": not uncertain_clearance},
                           reason="opening wall-end clearance is within numeric uncertainty of policy minimum" if uncertain_clearance and not failures else None))
    failures = []
    spacing_failures = []
    uncertain = []
    spacing_targets = 0
    analyzed_overlaps = {(left, right) for left, right, _ in opening_analysis.overlaps} if opening_analysis else None
    for i, left in enumerate(candidate.openings):
        a = LineString([(float(p.x), float(p.y)) for p in left.segment])
        for right in candidate.openings[i + 1:]:
            b = LineString([(float(p.x), float(p.y)) for p in right.segment])
            if ((left.id, right.id) in analyzed_overlaps if analyzed_overlaps is not None
                else a.intersection(b).length > 1e-8 or a.intersects(b) and a.distance(b) <= 1e-8):
                failures.append(_finding("OP-04", "OPENINGS_OVERLAP", "Opening intervals overlap or touch at an ambiguous endpoint.", (left.id, right.id)))
            elif stage != "foundational" and left.kind.value == right.kind.value == "window" and set(left.rooms) == set(right.rooms):
                spacing_targets += 1
                minimum = policy.data["openings"]["spacing"].get("window_spacing_min", 0)
                if a.distance(b) + 1e-8 < minimum:
                    grouped = policy.data["openings"]["spacing"].get("allow_grouped_window_spacing_exception", False)
                    finding = _finding("OP-04", "WINDOW_SPACING_TOO_SMALL" if not grouped else "WINDOW_GROUPING_UNSPECIFIED",
                                       "Windows on the same room lack required spacing." if not grouped else "Policy permits grouped windows, but the candidate contract does not identify window groups.",
                                       (left.id, right.id), a.distance(b), minimum, "project units")
                    (uncertain if grouped else spacing_failures).append(finding)
    results.append(_rr("OP-04", failures))
    if stage != "foundational":
        results.append(_rr("OP-14", spacing_failures + uncertain,
                           status="undetermined" if uncertain and not spacing_failures else "not_applicable" if not spacing_targets else None,
                           measurements={"analysis_complete": not uncertain},
                           reason="window grouping exception cannot be established from candidate data" if uncertain and not spacing_failures else None))
    failures = []
    for opening in ([] if stage == "foundational" else candidate.openings):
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
    interior_interfaces = [opening for opening in candidate.openings if len(opening.rooms) == 2]
    if stage != "foundational": results.append(_rr("OP-05", failures, status="not_applicable" if not interior_interfaces else None))
    main = [opening for opening in candidate.openings if opening.role.value == "main_entrance"]
    failures = []
    if stage != "foundational" and len(main) != 1:
        failures.append(_finding("OP-06", "MAIN_ENTRANCE_COUNT", "Exactly one designated main entrance is required.", tuple(item.id for item in main), len(main), 1, "openings"))
    elif stage != "foundational" and main[0].rooms:
        owner = room_by_id.get(main[0].rooms[0])
        eligible_types = {RoomType(value) for value in policy.data["openings"]["main_entrance"]["eligible_room_types"]}
        if owner is None or owner.type not in eligible_types:
            failures.append(_finding("OP-06", "MAIN_ENTRANCE_OWNER_NOT_PUBLIC", "Main entrance must open into a public or semi-outdoor room.", (main[0].id, *main[0].rooms)))
    if stage != "foundational": results.append(_rr("OP-06", failures))
    failures = []
    present = {(opening.role.value, owner) for opening in candidate.openings for owner in opening.rooms}
    trusted_room_ids = {room.id for room in req.rooms}
    for role, room_id in (() if stage == "foundational" else req.required_openings):
        if room_id not in trusted_room_ids:
            failures.append(_finding("OP-07", "REQUIRED_OPENING_ROOM_UNKNOWN", "A trusted required opening refers to an unknown requirement room.", (room_id,), None, role))
            continue
        if (role, room_id) not in present:
            failures.append(_finding("OP-07", "REQUIRED_OPENING_MISSING", "A trusted required opening is missing.", (room_id,), None, role))
    for opening in ([] if stage == "foundational" else candidate.openings):
        if opening.role.value == "vehicle_access" and (not opening.rooms or room_by_id.get(opening.rooms[0]) is None or room_by_id[opening.rooms[0]].type != RoomType.GARAGE):
            failures.append(_finding("OP-07", "VEHICLE_ACCESS_NOT_GARAGE", "Vehicle access must be assigned to a garage under architectural policy.", (opening.id, *opening.rooms)))
        if opening.role.value == "daylight" and len(opening.rooms) == 2:
            owner_types = {room_by_id[owner].type for owner in opening.rooms if owner in room_by_id}
            if owner_types == {RoomType.LIVING_ROOM, RoomType.VERANDA} and not policy.data["openings"]["daylight"].get("allow_living_veranda_interface", False):
                failures.append(_finding("OP-07", "DAYLIGHT_INTERFACE_NOT_ALLOWED", "Policy does not allow a daylight opening across the living room and veranda interface.", (opening.id, *opening.rooms)))
    required_garages = tuple(room for room in req.rooms if room.type == RoomType.GARAGE)
    for garage in required_garages:
        if not any(opening.role.value == "vehicle_access" and garage.id in opening.rooms for opening in candidate.openings):
            failures.append(_finding("OP-07", "GARAGE_VEHICLE_ACCESS_MISSING", "Each required garage needs an explicit vehicle-access opening assigned to that garage.", (garage.id,)))
    relevant_openings = [opening for opening in candidate.openings if opening.role.value in {"vehicle_access", "daylight"}]
    has_opening_requirement = bool(req.required_openings) or bool(required_garages) or bool(relevant_openings)
    if stage != "foundational": results.append(_rr("OP-07", failures, status="not_applicable" if not has_opening_requirement else None))
    if stage == "foundational":
        results = [item for item in results if item.rule_id in {"OP-01", "OP-02", "OP-04"}]
    elif stage == "critical":
        results = [item for item in results if item.rule_id not in {"OP-01", "OP-02", "OP-04"}]
    return results, matched
