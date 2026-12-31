"""Candidate-dependent geometric assistance for incomplete V3 designs."""

from __future__ import annotations

from itertools import combinations

from shapely.geometry import Polygon
from shapely.ops import unary_union

from ..evaluation.contracts import ContractError, ResourceLimitError, parse_candidate_json, validate_candidate
from ..evaluation.domain import Candidate
from ..evaluation.spatial_analysis.geometry import _grid_rectangle, _linear_length, _room_shapes, _shape
from .context import TaskContext
from .contracts import CommunicationError, OperationStatus, Response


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
) -> Response[dict]:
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
    invalid_shapes = [room_id for room_id, shape in shapes.items()
                      if not shape.is_valid or shape.is_empty or shape.area <= 0]
    if invalid_shapes:
        return Response(CAPABILITY, context.id, OperationStatus.PARTIAL,
                        data={"complete_plan_validity": "not_evaluated", "rooms": [],
                              "geometry_errors": [{"room_id": room_id, "reason": "room polygon is not a simple positive-area polygon"}
                                                  for room_id in invalid_shapes]},
                        limitations=("Invalid room polygons were excluded from geometric measurements.",
                                     "This capability does not establish complete-plan validity."))

    requested = {item.id: item for item in context.requirements.rooms}
    size_policy = context.policy.data["room_sizes"]
    rooms = []
    for room_id in (selected if "room_measurements" in selected_topics else ()):
        room, shape = room_by_id[room_id], shapes[room_id]
        bounds = shape.bounds
        measured = {
            "room_id": room_id,
            "area": shape.area,
            "bounding_width": bounds[2] - bounds[0],
            "bounding_length": bounds[3] - bounds[1],
            "bounding_box": list(bounds),
            "perimeter": shape.length,
            "contained_in_buildable_boundary": bool(boundary.covers(shape)),
        }
        requirement = requested.get(room_id)
        if requirement is not None:
            size = size_policy[requirement.type.value][requirement.size]
            measured["requested_dimensions"] = {
                "requirement_size": requirement.size,
                "area": {"actual": shape.area, "minimum": size["min_area"], "maximum": size["max_area"],
                         "below_minimum_by": max(0.0, size["min_area"] - shape.area),
                         "above_maximum_by": max(0.0, shape.area - size["max_area"])},
            }
            minimum_width = size.get("min_usable_width")
            if minimum_width is not None:
                witness, complete = _grid_rectangle(shape, minimum_width)
                measured["requested_dimensions"]["minimum_usable_width"] = {
                    "required": minimum_width,
                    "analysis_status": "complete" if complete else "resource_limited",
                    "witness": list(witness) if witness is not None else None,
                }
        else:
            measured["requested_dimensions"] = {"status": "unavailable", "reason": "room ID is not in trusted task requirements"}
        rooms.append(measured)

    pairs = normalized_pairs if normalized_pairs is not None else tuple(combinations(selected, 2))
    if "relationships" in selected_topics and len(pairs) > _MAX_PAIR_CHECKS:
        return Response(CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                        error=CommunicationError("geometry_pair_limit", "room relationship analysis exceeded its pair limit", ("room_ids",)))
    overlaps, adjacency = [], []
    for left_id, right_id in (pairs if "relationships" in selected_topics else ()):
        left, right = shapes[left_id], shapes[right_id]
        overlap = left.intersection(right).area
        if overlap > 0:
            overlaps.append({"room_ids": [left_id, right_id], "area": overlap})
        shared = left.boundary.intersection(right.boundary)
        if not shared.is_empty and shared.length > 0:
            adjacency.append({"room_ids": [left_id, right_id], "shared_wall_length": shared.length,
                              "segments": _line_segment_data(shared), "accessibility": "not_established"})

    data = {
        "complete_plan_validity": "not_evaluated",
        "inventory": {"submitted_room_ids": list(selected),
                      "missing_required_room_ids": sorted(set(requested) - set(room_by_id)),
                      "submitted_opening_ids": [opening.id for opening in candidate.openings],
                      "missing_openings_not_interpreted_as_failures": True},
    }
    if "room_measurements" in selected_topics:
        data["rooms"] = rooms
    if "relationships" in selected_topics:
        data["overlaps"] = overlaps
        data["adjacent_pairs"] = adjacency
    if "exterior_exposure" in selected_topics:
        data["exterior_exposure"] = [
            _exposure_data(room_id, room_by_id[room_id], shapes, requested.get(room_id), context)
            for room_id in selected
        ]
    if "remaining_space" in selected_topics:
        occupied = unary_union(list(shapes.values())) if shapes else Polygon()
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
    return Response(CAPABILITY, context.id, OperationStatus.OK, data=data, limitations=tuple(limitations))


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
    shared = [other.boundary for other_id, other in shapes.items() if other_id != room_id]
    exposed = shapes[room_id].boundary.difference(unary_union(shared) if shared else Polygon())
    length = _linear_length(exposed)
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
