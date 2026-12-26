"""Opening symbols and colors for floor-plan presentation."""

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
