"""Strict versioned external document decoders for the evaluation boundary."""

from __future__ import annotations

import json
import re
import tomllib
from decimal import Decimal, InvalidOperation
from typing import Any

from shapely.geometry import Polygon as ShapelyPolygon

from .domain import (
    Candidate,
    Opening,
    OpeningKind,
    OpeningRole,
    Point2,
    Polygon2,
    Requirements,
    Room,
    RoomRequirement,
    RoomType,
)

MAX_DOCUMENT_BYTES = 2_000_000
MAX_ROOMS = 256
MAX_OPENINGS = 2048
MAX_VERTICES = 4096
ID_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
ROOM_TYPES = frozenset(RoomType)


class ContractError(ValueError):
    """Malformed external document, with a stable field path."""


class ResourceLimitError(ContractError):
    """Input exceeds a trusted operational size bound."""


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _bad_constant(value):
    raise ContractError(f"non-finite number {value} is not allowed")


def _json(text: str) -> Any:
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise ResourceLimitError(f"document exceeds {MAX_DOCUMENT_BYTES} UTF-8 bytes")
    try:
        return json.loads(
            text,
            parse_float=Decimal,
            parse_int=int,
            parse_constant=_bad_constant,
            object_pairs_hook=_pairs,
        )
    except (json.JSONDecodeError, InvalidOperation, RecursionError, UnicodeError) as exc:
        raise ContractError(f"invalid JSON: {exc}") from exc


def _mapping(value, path: str, fields: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{path} must be an object")
    extra = set(value) - fields
    missing = fields - set(value)
    if extra:
        raise ContractError(f"{path} has unsupported fields: {', '.join(sorted(extra))}")
    if missing:
        raise ContractError(f"{path} is missing fields: {', '.join(sorted(missing))}")
    return value


def _number(value: Any, path: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        raise ContractError(f"{path} must be a finite JSON number")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation as exc:
        raise ContractError(f"{path} must be a finite number") from exc
    if not number.is_finite() or abs(number) > Decimal("100000000"):
        raise ResourceLimitError(f"{path} is non-finite or outside the supported numeric range")
    if number % Decimal("0.01") != 0:
        raise ContractError(f"{path} must use the 0.01 project-unit coordinate grid")
    return number


def _finite_number(value: Any, path: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        raise ContractError(f"{path} must be a finite JSON number")
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    if not number.is_finite() or number < 0 or number > Decimal("1000000000000000"):
        raise ContractError(f"{path} is non-finite or outside the supported numeric range")
    return number


def _point(value: Any, path: str) -> Point2:
    if not isinstance(value, list) or len(value) != 2:
        raise ContractError(f"{path} must be [x, y]")
    return Point2(_number(value[0], f"{path}[0]"), _number(value[1], f"{path}[1]"))


def _polygon(value: Any, path: str) -> Polygon2:
    if not isinstance(value, list) or not 4 <= len(value) <= MAX_VERTICES:
        if not isinstance(value, list) or len(value) > MAX_VERTICES:
            raise ResourceLimitError(f"{path} exceeds the {MAX_VERTICES}-point polygon limit")
        raise ContractError(f"{path} must contain at least 4 points")
    points = [_point(point, f"{path}[{index}]") for index, point in enumerate(value)]
    if points[0] == points[-1]:
        points.pop()
    changed = True
    while changed and len(points) >= 4:
        changed = False
        for index, current in enumerate(points):
            previous, following = points[index - 1], points[(index + 1) % len(points)]
            cross = ((current.x - previous.x) * (following.y - current.y)
                     - (current.y - previous.y) * (following.x - current.x))
            between = ((current.x - previous.x) * (current.x - following.x) <= 0
                       and (current.y - previous.y) * (current.y - following.y) <= 0)
            if cross == 0 and between:
                points.pop(index)
                changed = True
                break
    area2 = sum(points[index].x * points[(index + 1) % len(points)].y
                - points[(index + 1) % len(points)].x * points[index].y
                for index in range(len(points)))
    if area2 < 0:
        points.reverse()
    if points:
        start = min(range(len(points)), key=lambda index: (points[index].x, points[index].y))
        points = points[start:] + points[:start]
    return Polygon2(tuple(points))


def _id(value: Any, path: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ContractError(f"{path} must match [A-Za-z][A-Za-z0-9_-]* (maximum 64 characters)")
    return value


def _room_type(value: Any, path: str) -> RoomType:
    try:
        return RoomType(value)
    except (ValueError, TypeError) as exc:
        raise ContractError(f"{path} is not a supported room type") from exc


def parse_candidate_json(text: str) -> Candidate:
    root = _mapping(_json(text), "candidate", {"schema_version", "rooms", "openings"})
    if type(root["schema_version"]) is not int or root["schema_version"] != 1:
        raise ContractError("candidate.schema_version must be 1")
    rooms_doc, openings_doc = root["rooms"], root["openings"]
    if not isinstance(rooms_doc, list) or len(rooms_doc) > MAX_ROOMS:
        if isinstance(rooms_doc, list) and len(rooms_doc) > MAX_ROOMS:
            raise ResourceLimitError(f"candidate.rooms exceeds the {MAX_ROOMS}-room limit")
        raise ContractError(f"candidate.rooms must be an array of at most {MAX_ROOMS} rooms")
    if not isinstance(openings_doc, list) or len(openings_doc) > MAX_OPENINGS:
        if isinstance(openings_doc, list) and len(openings_doc) > MAX_OPENINGS:
            raise ResourceLimitError(f"candidate.openings exceeds the {MAX_OPENINGS}-opening limit")
        raise ContractError(f"candidate.openings must be an array of at most {MAX_OPENINGS} openings")
    rooms = []
    for index, raw in enumerate(rooms_doc):
        path = f"candidate.rooms[{index}]"
        optional = ({key for key in ("attached_to", "name") if key in raw}
                    if isinstance(raw, dict) else set())
        data = _mapping(raw, path, {"id", "type", "polygon", *optional})
        if "name" in data and (not isinstance(data["name"], str) or len(data["name"]) > 120):
            raise ContractError(path + ".name must be a string of at most 120 characters")
        rooms.append(Room(
            _id(data["id"], path + ".id"), _room_type(data["type"], path + ".type"),
            _polygon(data["polygon"], path + ".polygon"),
            _id(data["attached_to"], path + ".attached_to") if data.get("attached_to") is not None else None,
            data.get("name"),
        ))
    openings = []
    for index, raw in enumerate(openings_doc):
        path = f"candidate.openings[{index}]"
        data = _mapping(raw, path, {"id", "kind", "role", "segment", "rooms"})
        segment = data["segment"]
        if not isinstance(segment, list) or len(segment) != 2:
            raise ContractError(path + ".segment must contain two points")
        try:
            kind, role = OpeningKind(data["kind"]), OpeningRole(data["role"])
        except (ValueError, TypeError) as exc:
            raise ContractError(path + " has an unsupported kind or role") from exc
        owners = data["rooms"]
        if not isinstance(owners, list) or len(owners) not in (1, 2):
            raise ContractError(path + ".rooms must contain one exterior owner or two interior owners")
        owners = tuple(sorted(_id(owner, path + ".rooms") for owner in owners))
        endpoints = tuple(sorted((_point(segment[0], path + ".segment[0]"), _point(segment[1], path + ".segment[1]")), key=lambda point: (point.x, point.y)))
        openings.append(Opening(
            _id(data["id"], path + ".id"), kind, role,
            (endpoints[0], endpoints[1]),
            owners,
        ))
    if len({room.id for room in rooms}) != len(rooms):
        raise ContractError("candidate room IDs must be unique")
    if len({opening.id for opening in openings}) != len(openings):
        raise ContractError("candidate opening IDs must be unique")
    return Candidate(tuple(rooms), tuple(openings))


def validate_candidate(candidate: Candidate) -> None:
    """Recheck typed callers at the public evaluation boundary."""
    if not isinstance(candidate, Candidate):
        raise ContractError("candidate must be a decoded Candidate")
    if len(candidate.rooms) > MAX_ROOMS:
        raise ResourceLimitError(f"candidate.rooms exceeds the {MAX_ROOMS}-room limit")
    if len(candidate.openings) > MAX_OPENINGS:
        raise ResourceLimitError(f"candidate.openings exceeds the {MAX_OPENINGS}-opening limit")
    if len({room.id for room in candidate.rooms}) != len(candidate.rooms):
        raise ContractError("candidate room IDs must be unique")
    if len({opening.id for opening in candidate.openings}) != len(candidate.openings):
        raise ContractError("candidate opening IDs must be unique")
    for room in candidate.rooms:
        _id(room.id, "candidate room id")
        if not isinstance(room.type, RoomType):
            raise ContractError(f"room {room.id}.type must be a RoomType")
        if room.name is not None and (not isinstance(room.name, str) or len(room.name) > 120):
            raise ContractError(f"room {room.id}.name must be a string of at most 120 characters")
        if room.attached_to is not None:
            _id(room.attached_to, f"room {room.id}.attached_to")
        if not isinstance(room.polygon, Polygon2):
            raise ContractError(f"room {room.id}.polygon must be a Polygon2")
        if len(room.polygon.vertices) > MAX_VERTICES:
            raise ResourceLimitError(f"room {room.id}.polygon exceeds the {MAX_VERTICES}-point limit")
        if len(room.polygon.vertices) < 4:
            raise ContractError(f"room {room.id}.polygon must contain between 4 and {MAX_VERTICES} points")
        for index, point in enumerate(room.polygon.vertices):
            if not isinstance(point, Point2):
                raise ContractError(f"room {room.id}.polygon[{index}] must be a Point2")
            _number(point.x, f"room {room.id}.polygon[{index}].x")
            _number(point.y, f"room {room.id}.polygon[{index}].y")
    for opening in candidate.openings:
        _id(opening.id, "candidate opening id")
        if not isinstance(opening.kind, OpeningKind) or not isinstance(opening.role, OpeningRole):
            raise ContractError(f"opening {opening.id} has an unsupported kind or role")
        if len(opening.segment) != 2 or not all(isinstance(point, Point2) for point in opening.segment):
            raise ContractError(f"opening {opening.id}.segment must contain two Point2 values")
        for point in opening.segment:
            _number(point.x, f"opening {opening.id}.segment.x")
            _number(point.y, f"opening {opening.id}.segment.y")
        if len(opening.rooms) not in (1, 2) or len(set(opening.rooms)) != len(opening.rooms):
            raise ContractError(f"opening {opening.id}.rooms must contain one or two distinct owners")
        for owner in opening.rooms:
            _id(owner, f"opening {opening.id}.rooms")


def _requirements(document: Any) -> Requirements:
    if not isinstance(document, dict):
        raise ContractError("requirements must be an object or TOML table")
    required_fields = {"schema_version", "size", "rooms", "buildable"}
    allowed_fields = required_fields | {"units", "max_occupied_area", "required_openings"}
    extra = set(document) - allowed_fields
    missing = required_fields - set(document)
    if extra or missing:
        detail = []
        if extra:
            detail.append("unsupported fields: " + ", ".join(sorted(extra)))
        if missing:
            detail.append("missing fields: " + ", ".join(sorted(missing)))
        raise ContractError("requirements " + "; ".join(detail))
    root = document
    if type(root["schema_version"]) is not int or root["schema_version"] != 1:
        raise ContractError("requirements.schema_version must be 1")
    if root.get("units", "project") != "project":
        raise ContractError("requirements.units must be 'project'")
    size = root["size"]
    if size not in {"small", "medium", "large"}:
        raise ContractError("requirements.size must be small, medium, or large")
    if not isinstance(root["buildable"], dict):
        raise ContractError("requirements.buildable must be an object or TOML table")
    buildable = _mapping(root["buildable"], "requirements.buildable", {"front", "polygon"} if "polygon" in root["buildable"] else {"front", "rectangle"})
    front = buildable["front"]
    if front not in {"north", "south", "east", "west"}:
        raise ContractError("requirements.buildable.front must be north, south, east, or west")
    if "polygon" in buildable:
        boundary = _polygon(buildable["polygon"], "requirements.buildable.polygon")
    else:
        rect = buildable["rectangle"]
        if not isinstance(rect, dict) or set(rect) - {"origin", "width", "length"} or not {"width", "length"} <= set(rect):
            raise ContractError("requirements.buildable.rectangle needs width and length and may include origin")
        origin = _point(rect.get("origin", [0, 0]), "requirements.buildable.rectangle.origin")
        width, length = _number(rect["width"], "buildable.rectangle.width"), _number(rect["length"], "buildable.rectangle.length")
        if width <= 0 or length <= 0:
            raise ContractError("buildable rectangle dimensions must be positive")
        boundary = Polygon2((origin, Point2(origin.x + width, origin.y), Point2(origin.x + width, origin.y + length), Point2(origin.x, origin.y + length)))
    geometry = ShapelyPolygon([(float(point.x), float(point.y)) for point in boundary.vertices])
    if not geometry.is_valid or geometry.area <= 0:
        raise ContractError("requirements.buildable polygon must be simple and have positive area")
    rooms_doc = root["rooms"]
    if isinstance(rooms_doc, list) and len(rooms_doc) > MAX_ROOMS:
        raise ResourceLimitError(f"requirements.rooms exceeds the {MAX_ROOMS}-room limit")
    if not isinstance(rooms_doc, list) or not rooms_doc:
        raise ContractError(f"requirements.rooms must be a nonempty array of at most {MAX_ROOMS} rooms")
    rooms = []
    for index, raw in enumerate(rooms_doc):
        path = f"requirements.rooms[{index}]"
        if not isinstance(raw, dict):
            raise ContractError(f"{path} must be an object")
        fields = {"id", "type", "name", "size", "attached_to"}
        required = {"id", "type"}
        if set(raw) - fields or required - set(raw):
            raise ContractError(f"{path} has unsupported or missing fields")
        data = raw
        if "name" in data and (not isinstance(data["name"], str) or len(data["name"]) > 120):
            raise ContractError(path + ".name must be a string of at most 120 characters")
        room_size = data.get("size", size)
        if room_size not in {"small", "medium", "large"}:
            raise ContractError(path + ".size must be small, medium, or large")
        rooms.append(RoomRequirement(_id(data["id"], path + ".id"), _room_type(data["type"], path + ".type"), room_size,
                                     _id(data["attached_to"], path + ".attached_to") if data.get("attached_to") is not None else None))
    if len({room.id for room in rooms}) != len(rooms):
        raise ContractError("requirement room IDs must be unique")
    room_types = {room.id: room.type for room in rooms}
    owner_counts = {}
    for room in rooms:
        if room.attached_to is not None:
            if room.type != RoomType.ATTACHED_BATHROOM or room.attached_to == room.id or room_types.get(room.attached_to) != RoomType.BEDROOM:
                raise ContractError(f"requirements room {room.id!r} has invalid attached-bathroom ownership")
            owner_counts[room.attached_to] = owner_counts.get(room.attached_to, 0) + 1
    if any(count > 1 for count in owner_counts.values()):
        raise ContractError("each requested bedroom may own at most one attached bathroom")
    max_area = _finite_number(root["max_occupied_area"], "requirements.max_occupied_area") if "max_occupied_area" in root else None
    if max_area is not None and max_area <= 0:
        raise ContractError("requirements.max_occupied_area must be positive")
    required_openings = root.get("required_openings", [])
    if not isinstance(required_openings, list):
        raise ContractError("requirements.required_openings must be an array")
    if len(required_openings) > MAX_OPENINGS:
        raise ResourceLimitError(f"requirements.required_openings exceeds the {MAX_OPENINGS}-opening limit")
    parsed_openings = []
    for index, item in enumerate(required_openings):
        data = _mapping(item, f"requirements.required_openings[{index}]", {"role", "room_id"})
        if data["role"] not in {value.value for value in OpeningRole}:
            raise ContractError(f"requirements.required_openings[{index}].role is unsupported")
        parsed_openings.append((data["role"], _id(data["room_id"], f"requirements.required_openings[{index}].room_id")))
    return Requirements(boundary, front, size, tuple(sorted(rooms, key=lambda room: room.id)), max_area, tuple(sorted(parsed_openings)))


def parse_requirements_json(text: str) -> Requirements:
    return _requirements(_json(text))


def parse_requirements_toml(text: str) -> Requirements:
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise ResourceLimitError(f"document exceeds {MAX_DOCUMENT_BYTES} UTF-8 bytes")
    try:
        return _requirements(tomllib.loads(text))
    except (tomllib.TOMLDecodeError, InvalidOperation) as exc:
        raise ContractError(f"invalid requirements TOML: {exc}") from exc
