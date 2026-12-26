"""Bundled, editable floor-plan requirement presets."""

from __future__ import annotations

from importlib.resources import files
from math import isfinite
from tomllib import load

from .domain import RoomType
from .floor_plan_preprocessing.config import (
    PreprocessingConfig,
    canonical_aspect_ratio,
    default_preprocessing_config,
)
from .floor_plan_preprocessing.contracts import (
    FloorLimits,
    PreprocessingRequest,
    RequestedRoom,
)
from .floor_plan_preprocessing.validation import validate_input

__all__ = [
    "available_requirement_presets",
    "requirement_document",
    "decode_requirement_document",
    "requirement_preset",
]

_PRESETS = {"full": "requirements.default.toml", "average": "requirements.average.toml"}


def available_requirement_presets() -> tuple[str, ...]:
    """Return the stable names of bundled requirement presets."""
    return tuple(_PRESETS)


def requirement_document(name: str) -> dict:
    """Load a fresh editable document for a bundled preset."""
    if not isinstance(name, str):
        raise TypeError("preset name must be a string")
    try:
        resource = _PRESETS[name.casefold()]
    except KeyError as exc:
        raise ValueError(f"Unknown requirement preset {name!r}") from exc
    with files("fpg_core").joinpath(resource).open("rb") as stream:
        return load(stream)


def decode_requirement_document(
    document: object,
    *,
    config: PreprocessingConfig | None = None,
) -> PreprocessingRequest:
    """Convert and validate a consumer-authored requirement document."""
    if not isinstance(document, dict):
        raise TypeError("requirement document must be an object")
    allowed = {"size", "floor_limits", "aspect_ratio", "rooms"}
    unknown = document.keys() - allowed
    if unknown:
        raise ValueError("Unknown requirement fields: " + ", ".join(sorted(unknown)))
    if not {"floor_limits", "aspect_ratio", "rooms"}.issubset(document):
        raise ValueError("requirement document is missing required fields")
    size = document.get("size")
    if size is not None and (not isinstance(size, str) or size not in {"small", "medium", "large"}):
        raise ValueError("size must be small, medium, or large")
    limits = document["floor_limits"]
    if not isinstance(limits, dict) or limits.keys() != {"max_width", "max_length"}:
        raise ValueError("floor_limits must contain max_width and max_length")
    width, length = limits["max_width"], limits["max_length"]
    for label, value in (("max_width", width), ("max_length", length)):
        if type(value) not in (int, float) or not isfinite(value) or value <= 0:
            raise ValueError(f"{label} must be a positive finite number")
    ratio = document["aspect_ratio"]
    if type(ratio) not in (int, float, str):
        raise TypeError("aspect_ratio must be a number or a ratio string")
    if isinstance(ratio, str):
        parts = ratio.split(":")
        if len(parts) != 2:
            raise ValueError("aspect_ratio must be a positive ratio such as '4:3'")
        try:
            numerator, denominator = (float(part) for part in parts)
        except ValueError as exc:
            raise ValueError("aspect_ratio must be a positive ratio such as '4:3'") from exc
        if not all(isfinite(part) and part > 0 for part in (numerator, denominator)):
            raise ValueError("aspect_ratio must be a positive ratio")
        ratio = numerator / denominator
    elif not isfinite(ratio) or ratio <= 0:
        raise ValueError("aspect_ratio must be positive and finite")
    active_config = config or default_preprocessing_config()
    canonical_ratio = canonical_aspect_ratio(ratio, active_config.supported_aspect_ratios)
    if canonical_ratio is None:
        raise ValueError("aspect_ratio is not a supported preprocessing ratio")
    rooms_payload = document["rooms"]
    if not isinstance(rooms_payload, list) or not rooms_payload:
        raise ValueError("rooms must be a non-empty array")
    rooms = []
    for index, item in enumerate(rooms_payload):
        if not isinstance(item, dict) or item.keys() - {"id", "name", "room_type", "requested_size"}:
            raise ValueError(f"rooms[{index}] contains invalid fields")
        if "room_type" not in item:
            raise ValueError(f"rooms[{index}].room_type is required")
        try:
            room_type = RoomType(item["room_type"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"rooms[{index}].room_type is unsupported") from exc
        requested_size = item.get("requested_size", size)
        if requested_size is not None and (
            not isinstance(requested_size, str)
            or requested_size not in {"small", "medium", "large"}
        ):
            raise ValueError(f"rooms[{index}].requested_size is unsupported")
        for field in ("id", "name"):
            if field in item and not isinstance(item[field], str):
                raise TypeError(f"rooms[{index}].{field} must be a string")
        if item.get("id") is not None and not item["id"].strip():
            raise ValueError(f"rooms[{index}].id cannot be empty")
        if requested_size is not None and (
            room_type, requested_size
        ) not in {(row.room_type, row.size) for row in active_config.room_sizes}:
            raise ValueError(
                f"rooms[{index}].requested_size is not configured for {room_type.value}"
            )
        rooms.append(RequestedRoom(
            room_type=room_type,
            id=item.get("id"),
            name=item.get("name"),
            requested_size=requested_size,
        ))
    request = PreprocessingRequest(FloorLimits(width, length), canonical_ratio, tuple(rooms))
    if len({room.id for room in rooms if room.id is not None}) != sum(
        room.id is not None for room in rooms
    ):
        raise ValueError("requirement room IDs must be unique")
    validate_input(request, active_config)
    return request


def requirement_preset(
    name: str,
    *,
    config: PreprocessingConfig | None = None,
) -> PreprocessingRequest:
    """Return a validated typed requirement input for a bundled preset."""
    return decode_requirement_document(requirement_document(name), config=config)
