"""One size category per M-A-1 requirement preset."""
from collections import Counter
from copy import deepcopy

from fpg_lab.foundation.inputs import FloorPlanRequest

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


def upgrade_preset(payload):
    """Preserve legacy room composition; resolve the old majority once, on migration."""
    if not isinstance(payload, dict) or "size" in payload:
        return payload
    rooms = payload.get("rooms")
    if not isinstance(rooms, list) or not all(isinstance(room, dict) for room in rooms):
        return payload  # an incomplete draft is not a valid legacy preset
    result = deepcopy(payload)
    counts = Counter(
        str(room["requested_size"]).strip().lower()
        for room in rooms
        if room.get("room_type") != "hallway" and room.get("requested_size")
    )
    tied = sorted(size for size, count in counts.items() if count == max(counts.values(), default=0))
    selected = "medium" if not tied or "medium" in tied else tied[0]
    result["size"] = selected if selected in SIZE_CATEGORIES else "medium"
    for room in result["rooms"]:
        room.pop("requested_size", None)
    return result
