"""Candidate-dependent geometric assistance for incomplete V3 designs."""

from __future__ import annotations

from itertools import combinations

from shapely.geometry import Polygon
from shapely.ops import nearest_points
from shapely.ops import unary_union

from ..evaluation.contracts import ContractError, ResourceLimitError, parse_candidate_json, validate_candidate
from ..evaluation.domain import Candidate, RoomType, fingerprint
from ..evaluation.spatial_analysis.geometry import _external_spans, _grid_rectangle, _linear_length, _room_shapes, _shape
from ..evaluation.mandatory.openings import _opening_checks
from ..evaluation.spatial_analysis.hallways import analyze_hallways
from .context import TaskContext
from .contracts import CommunicationError, OperationStatus, PartialCandidateData, Response


CAPABILITY = "analyze_partial_candidate"
_MAX_SELECTED_ROOMS = 128
_MAX_PAIR_CHECKS = 16_384


def analyze_partial_candidate(
    context: TaskContext,
    candidate_document: str | Candidate,
    *,
    room_ids: tuple[str, ...] | list[str] | None = None,
    room_pairs: tuple[tuple[str, str], ...] | list[tuple[str, str]] | None = None,
    topics: tuple[str, ...] | list[str] | None = None,
    include_remaining_space: bool = False,
) -> Response[PartialCandidateData]:
    """Analyze supplied room geometry without asserting architectural completeness.

    ``candidate_document`` uses the regular candidate JSON shape; unlike complete
    evaluation, the submitted inventory may be a strict subset of task rooms.
    """
    if type(include_remaining_space) is not bool:
        return _invalid(context, "include_remaining_space must be a boolean", "include_remaining_space")
    valid_topics = {"room_measurements", "relationships", "exterior_exposure", "remaining_space"}
    if topics is not None and (
        not isinstance(topics, (tuple, list)) or len(topics) > len(valid_topics)
        or any(not isinstance(topic, str) or topic not in valid_topics for topic in topics)
        or len(set(topics)) != len(topics)
    ):
        return _invalid(context, "topics must contain unique supported geometric topics", "topics")
    selected_topics = set(topics) if topics is not None else valid_topics - {"remaining_space"}
    if include_remaining_space:
        selected_topics.add("remaining_space")
    try:
        candidate = parse_candidate_json(candidate_document) if isinstance(candidate_document, str) else candidate_document
        validate_candidate(candidate)
    except ResourceLimitError as exc:
        return Response(CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                        error=CommunicationError("candidate_limit", str(exc), ("candidate",)))
    except (ContractError, TypeError, ValueError) as exc:
        return Response(CAPABILITY, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_candidate", str(exc), ("candidate",)))

    if room_ids is None:
        selected = tuple(room.id for room in candidate.rooms)
    else:
        if not isinstance(room_ids, (tuple, list)):
            return _invalid(context, "room_ids must be a sequence of room IDs", "room_ids")
        if len(room_ids) > _MAX_SELECTED_ROOMS:
            return Response(CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                            error=CommunicationError("selector_limit", f"room_ids may contain at most {_MAX_SELECTED_ROOMS} values", ("room_ids",)))
        if any(not isinstance(room_id, str) for room_id in room_ids) or len(set(room_ids)) != len(room_ids):
            return _invalid(context, "room_ids must contain unique strings", "room_ids")
        known = {room.id for room in candidate.rooms}
        unknown = sorted(set(room_ids) - known)
        if unknown:
            return _invalid(context, "room_ids must refer to submitted rooms", "room_ids")
        selected = tuple(room_ids)

    room_by_id = {room.id: room for room in candidate.rooms}
    if room_pairs is not None:
        if not isinstance(room_pairs, (tuple, list)) or len(room_pairs) > 256:
            return _invalid(context, "room_pairs must contain at most 256 room pairs", "room_pairs")
        if any(not isinstance(pair, (tuple, list)) or len(pair) != 2
               or not all(isinstance(item, str) for item in pair) or pair[0] == pair[1]
               for pair in room_pairs):
            return _invalid(context, "room_pairs must contain pairs of distinct room IDs", "room_pairs")
        normalized_pairs = tuple(tuple(sorted(pair)) for pair in room_pairs)
        if len(set(normalized_pairs)) != len(normalized_pairs):
            return _invalid(context, "room_pairs must be unique", "room_pairs")
        if any(item not in room_by_id for pair in normalized_pairs for item in pair):
            return _invalid(context, "room_pairs must refer to submitted rooms", "room_pairs")
    else:
        normalized_pairs = None
    if room_ids is None and normalized_pairs is not None:
        selected = tuple(sorted({room_id for pair in normalized_pairs for room_id in pair}))
    shapes = _room_shapes(candidate)
    boundary = _shape(context.requirements.buildable)
    geometry_errors = []
    supported = set()
    for room_id, shape in shapes.items():
        room = room_by_id[room_id]
        if not shape.is_valid or shape.is_empty or shape.area <= 0:
            geometry_errors.append({"room_id": room_id, "reason": "invalid or non-positive-area polygon"})
            continue
        coords = list(shape.exterior.coords)
        if any(abs(a[0] - b[0]) > 1e-9 and abs(a[1] - b[1]) > 1e-9
               for a, b in zip(coords, coords[1:])):
            geometry_errors.append({"room_id": room_id, "reason": "nonrectilinear polygon is unsupported by V3 room geometry"})
            continue
        if shape.interiors:
            geometry_errors.append({"room_id": room_id, "reason": "room polygons with holes are unsupported by V3"})
            continue
        supported.add(room_id)
    outside = {room_id for room_id in supported if not boundary.covers(shapes[room_id])}
    overlaps = []
    overlap_rooms = set()
    for left_id, right_id in combinations(sorted(supported), 2):
        overlap_area = shapes[left_id].intersection(shapes[right_id]).area
        if overlap_area > 0:
            overlap_rooms.update((left_id, right_id))
            overlaps.append({"room_ids": [left_id, right_id], "area": overlap_area})
    shared_owner_issues = set()
    for left_id, right_id in combinations(sorted(supported), 2):
        shared = shapes[left_id].boundary.intersection(shapes[right_id].boundary)
        if shared.length <= 0:
            continue
        for other_id in supported - {left_id, right_id}:
            if shared.intersection(shapes[other_id].boundary).length > 1e-8:
                shared_owner_issues.update((left_id, right_id, other_id))
    geometry_errors.extend({"room_id": room_id, "reason": "room lies outside the trusted buildable boundary"}
                           for room_id in sorted(outside))
    geometry_errors.extend({"room_id": room_id, "reason": "overlapping room geometry makes architectural measurements ambiguous"}
                           for room_id in sorted(overlap_rooms))
    geometry_errors.extend({"room_id": room_id, "reason": "shared wall has ambiguous ownership"}
                           for room_id in sorted(shared_owner_issues))
    verified = supported - outside - overlap_rooms - shared_owner_issues

    requested = {item.id: item for item in context.requirements.rooms}
    size_policy = context.policy.data["room_sizes"]
    rooms = []
    for room_id in (selected if "room_measurements" in selected_topics else ()):
        room, shape = room_by_id[room_id], shapes[room_id]
        if room_id not in supported:
            rooms.append({"room_id": room_id, "measurement_status": "unavailable",
                          "reason": "unsupported room geometry"})
            continue
        bounds = shape.bounds
        measured = {
            "room_id": room_id,
            "area": shape.area,
            "bounding_width": bounds[2] - bounds[0],
            "bounding_length": bounds[3] - bounds[1],
            "bounding_box": list(bounds),
            "perimeter": shape.length,
            "contained_in_buildable_boundary": room_id not in outside,
            "measurement_assurance": "verified_geometry" if room_id in verified else "ambiguous_or_out_of_bounds",
        }
        requirement = requested.get(room_id)
        if requirement is not None:
            type_policy = size_policy[requirement.type.value]
            size = type_policy[requirement.size]
            measured["requested_dimensions"] = {
                "requirement_size": requirement.size,
                "area": {"actual": shape.area, "minimum": size["min_area"], "maximum": size["max_area"],
                         "below_minimum_by": max(0.0, size["min_area"] - shape.area),
                         "above_maximum_by": max(0.0, shape.area - size["max_area"])},
            }
            if requirement.type in {RoomType.BEDROOM, RoomType.BATHROOM, RoomType.ATTACHED_BATHROOM,
                                    RoomType.LIVING_ROOM, RoomType.KITCHEN, RoomType.DINING_ROOM}:
                minimum_width = type_policy.get("min_usable_width")
                if minimum_width is not None:
                    witness, complete = _grid_rectangle(shape, minimum_width)
                    measured["requested_dimensions"]["minimum_usable_width"] = {
                        "required": minimum_width,
                        "analysis_status": "complete" if complete else "resource_limited",
                        "witness": list(witness) if witness is not None else None,
                        "satisfaction": "undetermined" if not complete else "satisfied" if witness else "not_satisfied",
                        "necessary_bounding_width_deficit": max(0.0, minimum_width - measured["bounding_width"]),
                        "deficit_note": "bounding-width deficit is a necessary-condition shortfall, not a substitute for the contained-region witness",
                        "requirement_class": "mandatory",
                    }
            if requirement.type == RoomType.GARAGE:
                minimum_width = type_policy.get("min_usable_width", 24)
                minimum_length = type_policy.get("min_usable_length", 48)
                witness, complete = _grid_rectangle(shape, minimum_width, minimum_length)
                if witness is None and complete:
                    witness, complete = _grid_rectangle(shape, minimum_length, minimum_width)
                measured["requested_dimensions"]["vehicle_region"] = {
                    "required_width": minimum_width, "required_length": minimum_length,
                    "analysis_status": "complete" if complete else "resource_limited",
                    "witness": list(witness) if witness else None,
                    "satisfaction": "undetermined" if not complete else "satisfied" if witness else "not_satisfied",
                    "requirement_class": "mandatory",
                }
            if requirement.type == RoomType.VERANDA:
                depth = type_policy.get("min_usable_depth", 15)
                witness, complete = _grid_rectangle(shape, depth)
                measured["requested_dimensions"]["usable_region"] = {
                    "required_square_side": depth,
                    "analysis_status": "complete" if complete else "resource_limited",
                    "witness": list(witness) if witness else None,
                    "satisfaction": "undetermined" if not complete else "satisfied" if witness else "not_satisfied",
                    "requirement_class": "mandatory; evaluator uses a square witness at the depth threshold",
                }
            if room_id not in verified:
                measured["requested_dimensions"]["assurance"] = "not_verified_due_to_geometry_issue"
            preferred = (context.policy.data.get("scoring", {}).get("rules", {}).get("SI-01", {})
                         .get("preferred_area_bands", {}).get(f"{requirement.type.value}_{requirement.size}"))
            if preferred is not None:
                measured["optional_quality_preference"] = {
                    "preferred_area_range": preferred, "classification": "quality preference; not mandatory",
                }
        else:
            measured["requested_dimensions"] = {"status": "unavailable", "reason": "room ID is not in trusted task requirements"}
        rooms.append(measured)

    pairs = normalized_pairs if normalized_pairs is not None else tuple(
        sorted({tuple(sorted((left, right))) for left in selected for right in room_by_id if left != right})
    )
    if "relationships" in selected_topics and len(pairs) > _MAX_PAIR_CHECKS:
        return Response(CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                        error=CommunicationError("geometry_pair_limit", "room relationship analysis exceeded its pair limit", ("room_ids",)))
    adjacency = []
    for left_id, right_id in (pairs if "relationships" in selected_topics else ()):
        left, right = shapes[left_id], shapes[right_id]
        shared = left.boundary.intersection(right.boundary)
        if not shared.is_empty and shared.length > 0:
            adjacency.append({"room_ids": [left_id, right_id], "shared_wall_length": shared.length,
                              "segments": _line_segment_data(shared), "accessibility": "not_established"})

    data = {
        "complete_plan_validity": "not_evaluated",
        "candidate_fingerprint": fingerprint(candidate),
        "coordinate_convention": {"x": "increasing right", "y": "increasing from front toward rear", "front_cardinal": context.requirements.front},
        "inventory": {"submitted_room_ids": [room.id for room in candidate.rooms],
                      "selected_room_ids": list(selected),
                      "missing_required_room_ids": sorted(set(requested) - set(room_by_id)),
                      "submitted_opening_ids": [opening.id for opening in candidate.openings],
                      "missing_openings_not_interpreted_as_failures": True},
    }
    if geometry_errors:
        data["geometry_errors"] = geometry_errors
    if "room_measurements" in selected_topics:
        data["rooms"] = rooms
    if "relationships" in selected_topics:
        data["overlaps"] = [item for item in overlaps if any(room_id in selected for room_id in item["room_ids"])]
        data["adjacent_pairs"] = adjacency
        relationships = []
        for left_id, right_id in pairs:
            if left_id not in supported or right_id not in supported:
                relationships.append({"room_ids": [left_id, right_id], "status": "unavailable",
                                      "reason": "one or both room geometries are unsupported"})
                continue
            left, right = shapes[left_id], shapes[right_id]
            left_center, right_center = left.centroid, right.centroid
            dx, dy = right_center.x - left_center.x, right_center.y - left_center.y
            front_delta = -dy
            nearest_left, nearest_right = nearest_points(left, right)
            overlap_region = left.intersection(right)
            relationships.append({
                "room_ids": [left_id, right_id],
                "geometric_distance": left.distance(right),
                "distance_kind": "straight-line polygon distance; not walking distance",
                "distance_witness": {"from": list(nearest_left.coords[0]), "to": list(nearest_right.coords[0])},
                "relative_position": {
                    "coordinate_delta": {"x": dx, "y": dy},
                    "right_of": dx > 1e-9, "left_of": dx < -1e-9,
                    "higher_y": dy > 1e-9, "lower_y": dy < -1e-9,
                    "front_of": front_delta > 1e-9,
                    "rear_of": front_delta < -1e-9,
                    "front_cardinal": context.requirements.front,
                },
                "overlap_area": left.intersection(right).area,
                "overlap_witness": list(overlap_region.representative_point().coords[0]) if overlap_region.area > 0 else None,
                "shared_wall_length": _linear_length(left.boundary.intersection(right.boundary)),
                "measurement_assurance": "verified_geometry" if left_id in verified and right_id in verified else "ambiguous_or_out_of_bounds",
            })
        data["room_relationships"] = relationships
    if "exterior_exposure" in selected_topics:
        exposure_shapes = {room_id: shapes[room_id] for room_id in supported}
        data["exterior_exposure"] = [
            (_exposure_data(room_id, room_by_id[room_id], exposure_shapes, requested.get(room_id), context)
             if room_id in supported else {"room_id": room_id, "status": "unavailable",
                                           "reason": "unsupported room geometry"})
            for room_id in selected
        ]
    hallway_results = {}
    if "room_measurements" in selected_topics and any(
        room_id in room_by_id and room_by_id[room_id].type == RoomType.HALLWAY for room_id in selected
    ):
        usable_shapes = {room_id: shapes[room_id] for room_id in verified}
        opening_results, matched = _opening_checks(candidate, context.requirements, context.policy, usable_shapes)
        submitted_opening_ids = {opening.id for opening in candidate.openings}
        invalid_opening_ids = {subject for result in opening_results for finding in result.findings
                               for subject in finding.subjects if subject in submitted_opening_ids}
        matched = {opening_id: value for opening_id, value in matched.items() if opening_id not in invalid_opening_ids}
        hallway_results = analyze_hallways(candidate, usable_shapes, matched, context.policy)
        for measured in rooms:
            room_id = measured["room_id"]
            if room_id in hallway_results:
                status, reason, opening_ids = hallway_results[room_id]
                measured.setdefault("requested_dimensions", {})["hallway_clearance"] = {
                    "status": status, "reason": reason, "opening_ids": list(opening_ids),
                    "requirement_class": "mandatory evaluator clearance analysis",
                }
    if "remaining_space" in selected_topics:
        occupied_shapes = [shapes[room_id] for room_id in supported]
        occupied = unary_union(occupied_shapes) if occupied_shapes else Polygon()
        remaining = boundary.difference(occupied)
        components = [part for part in _polygon_parts(remaining) if part.area > 1e-9]
        if len(components) > 256:
            return Response(CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                            error=CommunicationError("region_limit", "remaining-space analysis exceeded 256 connected regions", ("include_remaining_space",)))
        data["remaining_space"] = {
            "area": remaining.area,
            "regions": [{"area": part.area, "perimeter": part.length,
                         "bounding_box": list(part.bounds), "bounding_width": part.bounds[2] - part.bounds[0],
                         "bounding_length": part.bounds[3] - part.bounds[1],
                         "geometry": _polygon_coordinates(part)} for part in components],
            "fit_claim": "not_established",
        }
    limitations = [
        "Partial analysis does not establish architectural validity or official quality.",
        "Exterior exposure is provisional because additional rooms can make exposed walls interior.",
        "Bounding dimensions are not guaranteed usable dimensions for nonrectangular rooms.",
        "Room adjacency does not establish an accessible connection; opening and circulation rules were not evaluated.",
    ]
    if any(room.id not in requested for room in candidate.rooms):
        limitations.append("Rooms absent from trusted requirements have no requested-dimension comparison.")
    if geometry_errors:
        limitations.append("Measurements affected by unsupported, overlapping, ambiguous, or out-of-boundary geometry are not verified architectural facts.")
    status = OperationStatus.PARTIAL if geometry_errors else OperationStatus.OK
    return Response(CAPABILITY, context.id, status, data=data, limitations=tuple(limitations))


def _invalid(context: TaskContext, message: str, field: str) -> Response[dict]:
    return Response(CAPABILITY, context.id, OperationStatus.INVALID_INPUT,
                    error=CommunicationError("invalid_input", message, (field,)))


def _line_parts(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "LineString":
        return (geometry,)
    if hasattr(geometry, "geoms"):
        return tuple(line for part in geometry.geoms for line in _line_parts(part))
    return ()


def _line_segment_data(geometry):
    return [
        {"start": list(start), "end": list(end), "length": ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5}
        for line in _line_parts(geometry)
        for start, end in zip(line.coords, list(line.coords)[1:])
        if start != end
    ]


def _exposure_data(room_id, room, shapes, requirement, context):
    exposed = _external_spans(room_id, shapes)
    length = _linear_length(exposed)
    x0, y0, x1, y1 = shapes[room_id].bounds
    side_lengths = {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
    for segment in _line_segment_data(exposed):
        (sx, sy), (ex, ey) = segment["start"], segment["end"]
        if abs(sy - ey) <= 1e-8:
            side = "front" if abs(sy - y0) <= 1e-8 else "rear" if abs(sy - y1) <= 1e-8 else None
        elif abs(sx - ex) <= 1e-8:
            side = "left" if abs(sx - x0) <= 1e-8 else "right" if abs(sx - x1) <= 1e-8 else None
        else:
            side = None
        if side is not None:
            side_lengths[side] += segment["length"]
    thresholds = {
        "bedroom": "bedroom_min_length",
        "kitchen": "kitchen_min_length",
        "bathroom": "bathroom_min_length",
        "attached_bathroom": "attached_bathroom_min_length",
    }
    minimum = None
    if requirement is not None:
        key = thresholds.get(requirement.type.value)
        if key is not None:
            minimum = context.policy.data["rules"]["exterior_exposure"][key]
    return {
        "room_id": room_id,
        "segments": _line_segment_data(exposed),
        "length": length,
        "side_exposure_lengths": side_lengths,
        "front_cardinal": context.requirements.front,
        "required_minimum": minimum,
        "shortage": max(0.0, minimum - length) if minimum is not None else None,
        "status": "provisional",
        "reason": "later rooms may convert exposed walls into shared walls",
    }


def _polygon_parts(geometry):
    if geometry.is_empty:
        return ()
    if geometry.geom_type == "Polygon":
        return (geometry,)
    if hasattr(geometry, "geoms"):
        return tuple(part for item in geometry.geoms for part in _polygon_parts(item))
    return ()


def _polygon_coordinates(polygon):
    return {"exterior": [list(point) for point in polygon.exterior.coords[:-1]],
            "holes": [[list(point) for point in ring.coords[:-1]] for ring in polygon.interiors]}
