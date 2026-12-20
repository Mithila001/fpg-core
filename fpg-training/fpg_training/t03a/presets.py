"""One size category per M-A-2 requirement preset."""

from .inputs import FloorPlanRequest

from .sizing import SIZE_CATEGORIES


def validate_preset(payload):
    if not isinstance(payload, dict) or payload.get("size") not in SIZE_CATEGORIES:
        raise ValueError("Select a house size: small, medium or large")
    rooms = payload.get("rooms")
    if isinstance(rooms, list) and any(isinstance(room, dict) and "requested_size" in room for room in rooms):
        raise ValueError("Set size once at preset level; remove per-room requested_size")
    request = {key: value for key, value in payload.items() if key != "size"}
    normalized = FloorPlanRequest.model_validate(request).model_dump(mode="json")
    if any(room["room_type"] == "hallway" for room in normalized["rooms"]):
        raise ValueError("Select hallway count separately; do not supply hallway rooms")
    for room in normalized["rooms"]:
        room.pop("requested_size", None)
    return {"size": payload["size"], **normalized}


def core_request(preset):
    """Give every room the chosen category, so Core's legacy majority cannot change it."""
    return {
        **{key: value for key, value in preset.items() if key not in ("size", "rooms")},
        "rooms": [{**room, "requested_size": preset["size"]} for room in preset["rooms"]],
    }
