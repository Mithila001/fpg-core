"""Machine-readable guidance for the V3 candidate JSON contract."""

from __future__ import annotations

from ..evaluation.contracts import MAX_DOCUMENT_BYTES, MAX_OPENINGS, MAX_ROOMS, MAX_VERTICES
from ..evaluation.domain import OpeningKind, OpeningRole, RoomType
from .context import TaskContext
from .contracts import CandidateFormatData, CommunicationError, OperationStatus, Response


def get_candidate_format(context: TaskContext, *, detail: str = "compact") -> Response[CandidateFormatData]:
    """Describe the accepted candidate structure without validating a plan."""
    if not isinstance(detail, str) or detail not in {"compact", "detailed"}:
        return Response(
            capability="get_candidate_format",
            context_id=context.id,
            status=OperationStatus.INVALID_INPUT,
            error=CommunicationError("invalid_detail", "detail must be 'compact' or 'detailed'", ("detail",)),
        )
    data = {
            "schema_version": 1,
            "units": {"length": "project units", "area": "square project units", "units_per_metre": 10},
            "coordinates": {
                "origin": "project-defined",
                "x": "increases rightward",
                "y": "fixed project vertical axis",
                "front_orientation": context.requirements.front,
                "polygon_order": "vertices are closed implicitly; clockwise or counterclockwise input is accepted",
            },
            "limits": {
                "document_utf8_bytes": MAX_DOCUMENT_BYTES,
                "rooms": MAX_ROOMS,
                "openings": MAX_OPENINGS,
                "vertices_per_room": MAX_VERTICES,
                "coordinate_grid": 0.01,
                "absolute_coordinate_limit": 100000000,
                "identifier_pattern": "[A-Za-z][A-Za-z0-9_-]{0,63}",
            },
            "candidate": {
                "required_fields": ["schema_version", "rooms", "openings"],
                "optional_fields": [],
                "fields": {
                    "schema_version": {"type": "integer", "supported": [1]},
                    "rooms": {"type": "array", "maximum_items": MAX_ROOMS, "item": "room"},
                    "openings": {"type": "array", "maximum_items": MAX_OPENINGS, "item": "opening"},
                },
            },
            "room": {
                "required_fields": ["id", "type", "polygon"],
                "optional_fields": ["attached_to", "name"],
                "types": sorted(item.value for item in RoomType),
                "polygon": {
                    "representation": "array of [x, y] coordinate pairs",
                    "input_points": {"minimum": 4, "maximum": MAX_VERTICES},
                    "closure": "first point need not be repeated at the end",
                    "geometry": "architectural validation requires one simple, positive-area, hole-free rectilinear polygon and checks containment; parsing alone does not establish these properties",
                },
                "attached_to": "room ID; used for an attached_bathroom owner association",
                "name": "optional display label, maximum 120 characters",
            },
            "opening": {
                "required_fields": ["id", "kind", "role", "segment", "rooms"],
                "kinds": sorted(item.value for item in OpeningKind),
                "roles": sorted(item.value for item in OpeningRole),
                "segment": "two [x, y] endpoints lying on the relevant room wall boundary",
                "rooms": "one room ID for an exterior opening, or two distinct room IDs for an interior opening",
                "ownership": "the parser checks owner count and identifier form; evaluator checks whether owners, wall location, kind and role satisfy trusted policy",
            },
            "examples": {
                "rectangular_room": {
                    "id": "bedroom_1", "type": "bedroom",
                    "polygon": [[0, 0], [40, 0], [40, 35], [0, 35]],
                },
                "l_shaped_room": {
                    "id": "living_room_1", "type": "living_room",
                    "polygon": [[0, 0], [60, 0], [60, 20], [30, 20], [30, 45], [0, 45]],
                },
                "interior_connection": {
                    "id": "door_1", "kind": "door", "role": "connection",
                    "segment": [[40, 10], [40, 18]], "rooms": ["bedroom_1", "hallway_1"],
                },
                "exterior_window": {
                    "id": "window_1", "kind": "window", "role": "daylight",
                    "segment": [[10, 0], [20, 0]], "rooms": ["bedroom_1"],
                },
                "main_entrance": {
                    "id": "entrance_1", "kind": "door", "role": "main_entrance",
                    "segment": [[90, 0], [102, 0]], "rooms": ["living_room_1"],
                },
                "attached_bathroom_owner": {
                    "id": "ensuite_1", "type": "attached_bathroom", "attached_to": "bedroom_1",
                    "polygon": [[40, 0], [55, 0], [55, 20], [40, 20]],
                },
            },
            "validation": {
                "parser": "parse_candidate_json accepts only the structure and values described above",
                "evaluation": "successful parsing does not establish architectural validity; submit the parsed candidate to the evaluator with trusted requirements and policy",
            },
    }
    if detail == "compact":
        data["examples"] = {"candidate_skeleton": {
            "schema_version": 1, "rooms": [], "openings": [],
        }}
    if detail == "detailed":
        data["validation"]["candidate_identity"] = "there is no caller-supplied candidate ID field; use provenance.candidate_fingerprint for result association"
        data["validation"]["evaluation_identity"] = "V3 has no persistent evaluation ID; provenance also records evaluator_version, requirements_fingerprint and policy_fingerprint, while the response context_id identifies the trusted task snapshot"
        data["parser_contract"] = {
            "unknown_fields": "rejected at every object level",
            "duplicate_json_object_keys": "rejected",
            "room_polygon": "parser checks vertex count and coordinates; evaluator requires a simple, positive-area, hole-free rectilinear polygon",
            "opening_segment": "parser checks two valid coordinates; evaluator requires a positive-length axis-aligned interval and checks wall ownership",
            "owner_references": "parser checks one or two distinct valid IDs; evaluator checks that every owner exists",
            "architectural_validity": "not established by parsing or these structural examples",
        }
    return Response(
        capability="get_candidate_format",
        context_id=context.id,
        status=OperationStatus.OK,
        data=data,
        limitations=(
            "Examples are structural fragments, not complete candidates or validated floor plans.",
            "Whether an opening fits a wall or satisfies trusted dimensions and privacy rules is determined during evaluation.",
            "Accepted input is bounded by parser limits and canonical evaluator validation.",
        ),
    )
