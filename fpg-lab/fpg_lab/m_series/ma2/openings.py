"""Experiment-owned opening policy; use the public Core generator and shared domain."""
from math import isfinite

from fpg_core.floor_plan_openings import FloorPlanOpeningsConfig
from pydantic import TypeAdapter

OPENING_CONFIG = TypeAdapter(FloorPlanOpeningsConfig)


def decode_opening_config(payload):
    if not isinstance(payload, dict):
        raise ValueError("Opening generation configuration must be an object")
    config = OPENING_CONFIG.validate_python(payload)
    if not isfinite(config.solver.max_time_seconds):
        raise ValueError("Opening solver time limit must be finite")
    return config


OPENING_STAGE = "Openings"


# Presentation-only classification: cased passages remain traversable in the
# canonical plan, with their distinct purpose identifying the absent door leaf.
OPENING_STYLE = {
    "internal": ("Internal door", "#e7be78"),
    "bathroom": ("Bathroom door", "#c7a1ef"),
    "cased": ("Cased opening", "#65d4ab"),
    "front": ("Front entrance", "#f6a66c"),
    "back": ("Back entrance", "#f38ba8"),
    "window": ("Window", "#75beff"),
}


def opening_category(opening, rooms):
    if opening["opening_type"] == "window":
        return "window"
    purpose = opening.get("purpose")
    if purpose == "cased_opening":
        return "cased"
    if purpose == "main_entrance":
        return "front"
    if purpose == "secondary_entrance":
        return "back"
    if any(rooms.get(room_id, {}).get("room_type") in ("bathroom", "attached_bathroom")
           for room_id in opening.get("connected_room_ids", ())):
        return "bathroom"
    return "internal"
