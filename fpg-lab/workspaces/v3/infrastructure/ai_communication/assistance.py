"""Candidate-dependent opening and clearance-aware connectivity assistance."""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from math import isfinite

from shapely.geometry import LineString
from shapely.ops import unary_union

from ..evaluation.contracts import ContractError, ResourceLimitError, parse_candidate_json, validate_candidate
from ..evaluation.domain import OpeningKind, OpeningRole
from ..evaluation.mandatory.circulation import _routing_checks
from ..evaluation.mandatory.openings import _opening_checks
from ..evaluation.spatial_analysis.geometry import _external_spans, _room_shapes
from ..evaluation.spatial_analysis.hallways import analyze_hallways
from .context import TaskContext
from .contracts import (
    CommunicationError, ConnectivityData, OpeningOpportunitiesData,
    OperationStatus, Response,
)


_MAX_SEGMENTS = 256
_MAX_PAIRS = 256


def _line(points):
    return LineString([(float(point.x), float(point.y)) for point in points])


def _parts(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return (geometry,) if geometry.length > 1e-8 else ()
    if hasattr(geometry, "geoms"):
        return tuple(part for item in geometry.geoms for part in _parts(item))
    return ()


def _wall_records(geometry):
    """Return stable axis-aligned interval records from a wall geometry."""
    result = []
    for part in _parts(geometry):
        coords = list(part.coords)
        for start, end in zip(coords, coords[1:]):
            if abs(start[0] - end[0]) <= 1e-8 or abs(start[1] - end[1]) <= 1e-8:
                if LineString((start, end)).length > 1e-8:
                    result.append((start, end))
    return sorted(result, key=lambda pair: (pair[0][0], pair[0][1], pair[1][0], pair[1][1]))


def _as_segment(start, end):
    a, b = sorted((start, end))
    return [[a[0], a[1]], [b[0], b[1]]]


def _grid_value(value, rounding):
    return float((Decimal(str(value)) / Decimal("0.01")).to_integral_value(rounding=rounding) * Decimal("0.01"))


def _on_coordinate_grid(value):
    scaled = Decimal(str(value)) / Decimal("0.01")
    return scaled == scaled.to_integral_value()


def _policy_for(context, role, kind, owner_type=None):
    openings = context.policy.data["openings"]
    if kind == OpeningKind.WINDOW:
        table = openings["window"]
        specific = table.get(owner_type, {})
        return {
            "min_width": specific.get("min_width", table.get("min_width", 8)),
            "max_width": table.get("max_width"),
            "min_end_clearance": specific.get("min_end_clearance", table.get("min_end_clearance", 1)),
            "source": "window" + ("." + owner_type if owner_type in table else ""),
        }
    key = role.value if role.value in openings else "interior_door"
    table = openings.get(key, {})
    return {"min_width": table.get("min_width", 8), "max_width": table.get("max_width"),
            "min_end_clearance": table.get("min_end_clearance", 1), "source": key}


def _candidate(context, document, capability):
    try:
        if not isinstance(document, str):
            raise ContractError("candidate_document must be a JSON string")
        candidate = parse_candidate_json(document)
        validate_candidate(candidate)
        return candidate, None
    except ResourceLimitError as exc:
        return None, Response(capability, context.id, OperationStatus.RESOURCE_LIMIT,
                              error=CommunicationError("candidate_limit", str(exc), ("candidate_document",)))
    except (ContractError, TypeError, ValueError) as exc:
        return None, Response(capability, context.id, OperationStatus.INVALID_INPUT,
                              error=CommunicationError("invalid_candidate", str(exc), ("candidate_document",)))


def _valid_shapes(candidate):
    shapes = _room_shapes(candidate)
    valid = {}
    invalid = []
    for room_id, shape in shapes.items():
        coords = list(shape.exterior.coords)
        if (shape.is_valid and shape.area > 0 and not shape.interiors
                and all(abs(a[0] - b[0]) <= 1e-9 or abs(a[1] - b[1]) <= 1e-9
                        for a, b in zip(coords, coords[1:]))):
            valid[room_id] = shape
        else:
            invalid.append(room_id)
    return shapes, valid, invalid


def get_opening_opportunities(
    context: TaskContext,
    candidate_document: str,
    *,
    role: str,
    kind: str | None = None,
    room_ids: tuple[str, ...] = (),
    room_pairs: tuple[tuple[str, str], ...] = (),
    width: float | None = None,
    max_segments: int = 128,
) -> Response[OpeningOpportunitiesData]:
    """Describe bounded shared/exterior intervals suitable for a requested opening."""
    capability = "get_opening_opportunities"
    try:
        role_value = OpeningRole(role)
        default_kind = OpeningKind.WINDOW if role_value == OpeningRole.DAYLIGHT else OpeningKind.DOOR
        kind_value = OpeningKind(kind) if kind is not None else default_kind
        if type(max_segments) is not int or not 1 <= max_segments <= _MAX_SEGMENTS:
            raise ValueError("max_segments must be an integer from 1 through 256")
        if width is not None and (isinstance(width, bool) or not isinstance(width, (int, float)) or not isfinite(width) or width <= 0):
            raise ValueError("width must be a finite positive number")
        if width is not None and not _on_coordinate_grid(width):
            raise ValueError("width must be a multiple of the 0.01 project-unit grid")
        if not isinstance(room_ids, (tuple, list)) or len(room_ids) > _MAX_PAIRS:
            raise ValueError("room_ids must be a list or tuple of at most 256 strings")
        room_ids = tuple(room_ids)
        if not all(isinstance(item, str) and item for item in room_ids) or len(set(room_ids)) != len(room_ids):
            raise ValueError("room_ids must contain unique nonempty strings")
        if not isinstance(room_pairs, (tuple, list)) or len(room_pairs) > _MAX_PAIRS:
            raise ValueError("room_pairs must be a list or tuple of at most 256 pairs")
        if any(not isinstance(pair, (tuple, list)) or len(pair) != 2
               or not all(isinstance(item, str) and item for item in pair) or pair[0] == pair[1] for pair in room_pairs):
            raise ValueError("room_pairs must contain pairs of distinct room IDs")
        room_pairs = tuple(tuple(pair) for pair in room_pairs)
        normalized = tuple(tuple(sorted(pair)) for pair in room_pairs)
        if len(set(normalized)) != len(normalized):
            raise ValueError("room_pairs must be unique")
    except (TypeError, ValueError) as exc:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", str(exc), ("role", "kind", "width", "room_ids", "room_pairs", "max_segments")))

    candidate, error = _candidate(context, candidate_document, capability)
    if error:
        return error
    shapes, valid, invalid = _valid_shapes(candidate)
    by_id = {room.id: room for room in candidate.rooms}
    if invalid:
        return Response(capability, context.id, OperationStatus.PARTIAL,
                        data={"opportunities": [], "assurance": "unavailable", "invalid_room_ids": invalid},
                        limitations=("Invalid room geometry prevents reliable wall analysis.",))
    daylight_interface = (bool(room_pairs) and role_value == OpeningRole.DAYLIGHT and kind_value == OpeningKind.WINDOW
                          and context.policy.data["openings"]["daylight"].get("allow_living_veranda_interface", False))
    exterior = role_value != OpeningRole.CONNECTION and not daylight_interface
    if exterior and (room_pairs or role_value not in {OpeningRole.DAYLIGHT, OpeningRole.MAIN_ENTRANCE,
                                                       OpeningRole.SECONDARY_ENTRANCE, OpeningRole.VEHICLE_ACCESS}):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Exterior roles require room_ids and do not accept room_pairs.", ("room_ids", "room_pairs")))
    if daylight_interface and (room_ids or role_value != OpeningRole.DAYLIGHT):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Living-room/veranda daylight opportunities require room_pairs only.", ("room_pairs",)))
    if role_value == OpeningRole.CONNECTION and room_ids:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Connection opportunities require room_pairs only.", ("room_pairs",)))
    if role_value != OpeningRole.CONNECTION and not daylight_interface and room_pairs:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Exterior roles require room_ids.", ("room_ids", "room_pairs")))
    if exterior:
        pairs = tuple((room_id,) for room_id in (room_ids or tuple(sorted(by_id))))
    else:
        pairs = tuple(tuple(sorted(pair)) for pair in room_pairs)
    if any(owner not in by_id for pair in pairs for owner in pair):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "A selected room ID is absent from the submitted candidate.", ("room_ids", "room_pairs")))
    if any(shapes[left].intersection(shapes[right]).area > 0
           for index, left in enumerate(shapes) for right in tuple(shapes)[index + 1:]):
        return Response(capability, context.id, OperationStatus.PARTIAL,
                        data={"opportunities": [], "assurance": "unavailable"},
                        limitations=("Overlapping room geometry makes wall ownership ambiguous.",))
    if role_value == OpeningRole.CONNECTION and kind_value == OpeningKind.WINDOW:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "A window cannot be requested as a room connection.", ("kind",)))
    if role_value == OpeningRole.DAYLIGHT and kind_value != OpeningKind.WINDOW:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Daylight opportunities require a window.", ("kind",)))
    if role_value == OpeningRole.SECONDARY_ENTRANCE and kind_value != OpeningKind.DOOR:
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Secondary entrances require a closable door.", ("kind",)))
    if role_value == OpeningRole.MAIN_ENTRANCE and any(by_id[owner].type.value not in {"living_room", "veranda", "kitchen", "dining_room"} for (owner,) in pairs):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Main entrances must be owned by a public or semi-outdoor room.", ("room_ids",)))
    if role_value == OpeningRole.VEHICLE_ACCESS and any(by_id[owner].type.value != "garage" for (owner,) in pairs):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "Vehicle-access opportunities require garage owners.", ("room_ids",)))
    if (role_value == OpeningRole.CONNECTION and kind_value not in {OpeningKind.DOOR, OpeningKind.PASSAGE}
            or role_value == OpeningRole.MAIN_ENTRANCE and kind_value not in {OpeningKind.DOOR, OpeningKind.PASSAGE}
            or role_value == OpeningRole.VEHICLE_ACCESS and kind_value not in {OpeningKind.DOOR, OpeningKind.PASSAGE}):
        return Response(capability, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "The requested role does not support that opening kind.", ("role", "kind")))

    opportunities = []
    excluded = []
    limitations = ["Intervals are provisional because added rooms may convert exterior walls into shared walls."] if exterior else []
    trusted_room_requirements = {item.id: item for item in context.requirements.rooms}
    for owners in pairs:
        if role_value == OpeningRole.MAIN_ENTRANCE and any(item.role == OpeningRole.MAIN_ENTRANCE for item in candidate.openings):
            excluded.append({"rooms": list(owners), "reason": "a main entrance already exists"})
            continue
        if daylight_interface and {by_id[item].type.value for item in owners} != {"living_room", "veranda"}:
            excluded.append({"rooms": list(owners), "reason": "daylight interface requires a living room and veranda"})
            continue
        if len(owners) == 2:
            ensuite = next((by_id[item] for item in owners if by_id[item].type.value == "attached_bathroom"), None)
            if ensuite is not None:
                requirement = trusted_room_requirements.get(ensuite.id)
                trusted_owner = requirement.attached_to if requirement else None
                if (trusted_owner is None or ensuite.attached_to != trusted_owner
                        or trusted_owner not in owners or kind_value != OpeningKind.DOOR):
                    excluded.append({"rooms": list(owners), "reason": "attached bathroom access requires its trusted task owner and a closable door"})
                    continue
        if len(owners) == 2:
            wall = shapes[owners[0]].boundary.intersection(shapes[owners[1]].boundary)
            privacy_types = set(context.policy.data["openings"]["privacy"]["closable_interface_types"])
            sensitive = any(by_id[item].type.value in privacy_types or by_id[item].type.value == "attached_bathroom" for item in owners)
            if sensitive and kind_value != OpeningKind.DOOR:
                excluded.append({"rooms": list(owners), "reason": "privacy-sensitive interfaces require a closable door"})
                continue
        else:
            owner = owners[0]
            wall = _external_spans(owner, shapes)
        if len(owners) == 2:
            wall = wall.difference(unary_union([shape.boundary for room_id, shape in shapes.items()
                                                if room_id not in owners]))
        existing = []
        for item in candidate.openings:
            line = _line(item.segment)
            overlap = line.intersection(wall)
            if not overlap.is_empty:
                existing.append((item, overlap))
        # OP-04 treats endpoint contact as a conflict, so reserve one grid step
        # around every existing segment regardless of its declared owners.
        occupied = unary_union([line.buffer(0.01) for _, line in existing]) if existing else LineString()
        free = wall.difference(occupied)
        for start, end in _wall_records(free):
            length = LineString((start, end)).length
            local = _policy_for(context, role_value, kind_value, by_id[owners[0]].type.value)
            min_width, max_width, clearance = local["min_width"], local["max_width"], local["min_end_clearance"]
            requested = float(width) if width is not None else None
            geometric_fit = length + 1e-8 >= (requested if requested is not None else min_width) + 2 * clearance
            width_ok = requested is None or (requested + 1e-8 >= min_width
                                             and (max_width is None or requested - 1e-8 <= max_width))
            spacing_unknown = (kind_value == OpeningKind.WINDOW and any(item.kind == OpeningKind.WINDOW
                               and set(item.rooms) == set(owners)
                               for item, _ in existing)
                               and context.policy.data["openings"]["spacing"].get("window_spacing_min", 0) > 0)
            locally_suitable = geometric_fit and width_ok and not spacing_unknown
            feasible = None
            if requested is not None and geometric_fit:
                # Return possible opening-start coordinates, rounded inward to
                # the project's 0.01-unit grid so start + width is constructible.
                horizontal = abs(start[1] - end[1]) <= 1e-8
                lo = min(start[0], end[0]) if horizontal else min(start[1], end[1])
                hi = max(start[0], end[0]) if horizontal else max(start[1], end[1])
                first = _grid_value(lo + clearance, ROUND_CEILING)
                last = _grid_value(hi - requested - clearance, ROUND_FLOOR)
                if first <= last + 1e-8:
                    feasible = (_as_segment((first, start[1]) if horizontal else (start[0], first),
                                            (last, start[1]) if horizontal else (start[0], last)))
                else:
                    locally_suitable = False
            available_max_width = max(0.0, _grid_value(length - 2 * clearance, ROUND_FLOOR))
            grid_min_width = _grid_value(min_width, ROUND_CEILING)
            policy_max_width = _grid_value(max_width, ROUND_FLOOR) if max_width is not None else available_max_width
            grid_max_width = min(policy_max_width, available_max_width)
            width_range = ({"minimum": grid_min_width, "maximum": grid_max_width}
                           if grid_min_width <= grid_max_width else None)
            center_interval = None
            if feasible is not None:
                (first_x, first_y), (last_x, last_y) = feasible
                half = requested / 2
                center_interval = _as_segment(
                    (first_x + half, first_y) if horizontal else (first_x, first_y + half),
                    (last_x + half, last_y) if horizontal else (last_x, last_y + half),
                )
            restrictions = ["width", "wall_end_clearance"]
            if kind_value == OpeningKind.WINDOW:
                restrictions.append("window_spacing_not_established")
            opportunities.append({
                "rooms": list(owners), "role": role_value.value, "kind": kind_value.value,
                "wall_segment": _as_segment(start, end), "usable_length": length,
                "width_constraints": {"minimum": min_width, "maximum": max_width, "requested": requested},
                "feasible_center_interval": center_interval if locally_suitable else None,
                "feasible_start_interval": feasible if locally_suitable else None,
                "feasible_width_range": width_range if requested is None else None,
                "geometric_capacity": "sufficient" if geometric_fit else "insufficient",
                "local_restrictions": restrictions if locally_suitable else [],
                "assurance": "local_requirements_checked" if locally_suitable else "geometric_only",
                "policy_source": local["source"],
            })
            if len(opportunities) >= max_segments:
                limitations.append(f"Opportunity output capped at {max_segments} wall segments.")
                break
        if len(opportunities) >= max_segments:
            break
    limitations.extend(("Intervals exclude every submitted opening that geometrically intersects the candidate wall, regardless of declared ownership.",
                        "Existing openings are removed from geometric intervals. Window spacing against existing windows is reported as unestablished because the evaluator applies pair spacing after placement.",
                        "Local suitability checks width and end clearance only; traversal, hallway clearance, and overall validity are not established.",
                        "Policy end-clearance follows OP-03's existing half-remaining-segment semantics; that evaluator does not check asymmetric endpoint distances."))
    truncated = len(opportunities) >= max_segments
    if truncated:
        limitations.append(f"Opportunity output reached max_segments={max_segments}; additional opportunities may exist.")
    status = OperationStatus.PARTIAL if invalid or limitations else OperationStatus.OK
    return Response(capability, context.id, status,
                    data={"opportunities": opportunities, "excluded_pairs": excluded,
                          "assurance": "provisional" if exterior else "local_only", "truncated": truncated},
                    limitations=tuple(dict.fromkeys(limitations)))


def get_connectivity(context: TaskContext, candidate_document: str) -> Response[ConnectivityData]:
    """Project matched and clearance-validated connections from V3's routing analysis."""
    capability = "get_connectivity"
    candidate, error = _candidate(context, candidate_document, capability)
    if error:
        return error
    shapes, valid, invalid = _valid_shapes(candidate)
    if invalid:
        return Response(capability, context.id, OperationStatus.PARTIAL,
                        data={"adjacency": [], "opening_connections": [], "reachable_from_main_entrance": [],
                              "unreachable_established": [], "undetermined_destinations": [room.id for room in candidate.rooms],
                              "hallways": {}, "assurance": "unavailable"},
                        limitations=("Invalid room geometry prevents clearance-aware routing.",))
    matched_results, matched = _opening_checks(candidate, context.requirements, context.policy, valid)
    privacy_rule = next(item for item in matched_results if item.rule_id == "OP-05")
    privacy_findings = [
        {"code": finding.code, "message": finding.message, "subjects": list(finding.subjects)}
        for finding in privacy_rule.findings
    ]
    opening_ids = {opening.id for opening in candidate.openings}
    opening_rule_findings = [
        {"rule_id": result.rule_id, "code": finding.code,
         "message": finding.message, "subjects": list(finding.subjects)}
        for result in matched_results if result.rule_id in {"OP-01", "OP-02", "OP-03", "OP-04", "OP-05", "OP-06"}
        for finding in result.findings
    ]
    invalid_openings = {
        subject for finding in opening_rule_findings for subject in finding["subjects"]
        if subject in opening_ids
    }
    validated_matched = {opening_id: value for opening_id, value in matched.items()
                         if opening_id not in invalid_openings}
    hallway = analyze_hallways(candidate, valid, validated_matched, context.policy)
    routing_results, facts = _routing_checks(candidate, context.requirements, context.policy,
                                             valid, validated_matched, hallway, with_facts=True)
    adjacency = []
    ids = sorted(valid)
    for index, left in enumerate(ids):
        for right in ids[index + 1:]:
            shared = valid[left].boundary.intersection(valid[right].boundary)
            if shared.length > 1e-8:
                adjacency.append({"rooms": [left, right], "shared_wall_length": shared.length,
                                  "shared_wall_segments": [_as_segment(a, b) for a, b in _wall_records(shared)],
                                  "geometric_adjacency": True})
    by_opening = {item.id: item for item in candidate.openings}
    opening_connections = []
    for opening in candidate.openings:
        is_matched = opening.id in matched
        navigable = opening.id in facts["navigable_openings"] and opening.id not in invalid_openings
        privacy_issues = [item for item in privacy_findings if opening.id in item["subjects"]]
        validation_issues = [item for item in opening_rule_findings if opening.id in item["subjects"]]
        opening_connections.append({"opening_id": opening.id, "rooms": list(opening.rooms),
                                    "matched_to_wall": is_matched,
                                    "declared_connection": opening.role == OpeningRole.CONNECTION,
                                    "navigable": navigable,
                                    "status": "validated_navigable" if navigable else "matched_not_navigable" if is_matched else "unmatched"})
        opening_connections[-1]["privacy_status"] = "violation" if privacy_issues else "no_violation_found"
        opening_connections[-1]["privacy_findings"] = privacy_issues
        opening_connections[-1]["validation_findings"] = validation_issues
    starts = {node[0] for node in facts["entrance_nodes"]}
    graph = facts["portal_graph"]
    seen = set(facts["entrance_nodes"])
    queue = list(seen)
    for node in queue:
        for nxt in graph.get(node, ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    reachable = sorted({node[0] for node in seen})
    accessible_pairs = {
        tuple(sorted({left[0], right[0]}))
        for edges in facts["portal_edges"].values() for left, right in edges
    }
    for item in adjacency:
        item["validated_accessible"] = tuple(item["rooms"]) in accessible_pairs
    declared_complete = {room.id for room in context.requirements.rooms} <= set(by_id := {room.id: room for room in candidate.rooms})
    required_ids = {room.id for room in context.requirements.rooms}
    missing_required = required_ids - set(by_id)
    no_route = sorted(set(by_id) - set(reachable))
    undetermined = sorted(missing_required | (set(by_id) - set(reachable) if not declared_complete else set()))
    destination_status = {
        room_id: ("route_established" if room_id in reachable else
                  "undetermined_incomplete_inventory" if not declared_complete else
                  "no_route_in_submitted_openings")
        for room_id in sorted(by_id)
    }
    limitations = ["Reachability uses only submitted, wall-matched openings and the evaluator's clearance-aware portal calculation.",
                   "No route means no route was established using submitted openings; room inventory completeness alone does not establish candidate completion or permanent unreachability.",
                   "The candidate format has no completion marker, so permanent unreachability is not asserted.",
                   "Hallway clearance remains undetermined where the existing evaluator lacks two matched circulation openings or encounters collapsed geometry."]
    functional_accessibility = [
        {"rule_id": item.rule_id, "status": item.status, "reason": item.reason,
         "findings": [{"code": finding.code, "message": finding.message,
                       "subjects": list(finding.subjects)} for finding in item.findings]}
        for item in routing_results if item.rule_id in {"CI-01", "CI-02", "CI-03", "CI-04"}
    ]
    clearance_incomplete = (any(item["status"] == "undetermined" for item in functional_accessibility)
                            or any(value[0] == "undetermined" for value in hallway.values()))
    if clearance_incomplete:
        limitations.append("The existing evaluator reported bounded or numerical uncertainty; clearance assurance is incomplete.")
    route_evidence = [{"opening_id": opening_id,
                       "room_pairs": [[left[0], right[0]] for left, right in sorted(edges)],
                       "clearance_centers": [facts["portal_centers"].get((opening_id, left, right))
                                             for left, right in sorted(edges)]}
                      for opening_id, edges in sorted(facts["portal_edges"].items())]
    return Response(capability, context.id, OperationStatus.PARTIAL if undetermined or clearance_incomplete or not starts else OperationStatus.OK,
                    data={"adjacency": adjacency, "opening_connections": opening_connections,
                          "privacy_rule_status": privacy_rule.status,
                          "privacy_findings": privacy_findings,
                          "opening_rule_findings": opening_rule_findings,
                          "reachable_from_main_entrance": reachable,
                          "unreachable_established": [], "no_route_in_submitted_openings": no_route,
                          "undetermined_destinations": undetermined,
                          "destination_status": destination_status,
                          "missing_required_room_ids": sorted(missing_required),
                          "functional_accessibility": functional_accessibility,
                          "route_evidence": route_evidence,
                          "hallways": {key: {"status": value[0], "reason": value[1], "opening_ids": list(value[2])} for key, value in sorted(hallway.items())},
                          "assurance": "clearance_analysis_incomplete" if clearance_incomplete or not starts else "clearance_analyzed"},
                    limitations=tuple(limitations))
