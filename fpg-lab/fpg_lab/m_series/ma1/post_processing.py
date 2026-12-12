"""Project M-A-1's special sizing rules onto the existing geometry repair checks."""
from dataclasses import replace

from fpg_core.domain import RoomType

from .sizing import SPECIAL_DIMENSIONS


def _aspect(profile):
    return next((use for use in profile.hard_constraints if use.key == "aspect_ratio"), None)


def _spans(room):
    points = room.boundary.points
    return (
        max(p.x for p in points) - min(p.x for p in points),
        max(p.y for p in points) - min(p.y for p in points),
    )


def protection_profile(profile, plan):
    """Keep the solved veranda orientation during ordinary geometric expansion.

    Core's existing protection understands directional width/length ratios.
    All other hard constraints remain in place. If several verandas have mixed
    orientations, use the broad envelope and check the full rule afterwards.
    """
    use = _aspect(profile)
    if use is None or SPECIAL_DIMENSIONS not in use.settings:
        return profile
    settings = dict(use.settings)
    special = settings.pop(SPECIAL_DIMENSIONS)
    ratio = special["veranda_ratio"]
    lo, hi = ratio["min_ratio"], ratio["max_ratio"]
    orientations = set()
    for room in plan.rooms:
        if room.room_type is RoomType.VERANDA:
            width, length = _spans(room)
            orientations.add(width >= length)
    if orientations == {False}:
        minimum, maximum = 1 / hi, 1 / lo
    elif len(orientations) > 1:
        minimum, maximum = 1 / hi, hi
    else:
        minimum, maximum = lo, hi
    overrides = dict(settings.get("overrides", {}))
    overrides[RoomType.VERANDA] = {"min_ratio": minimum, "max_ratio": maximum}
    settings["overrides"] = overrides
    constraints = tuple(
        replace(item, settings=settings) if item is use else item for item in profile.hard_constraints
    )
    if special.get("side_exposure") and False in orientations:
        # ponytail: mixed veranda orientations protect all verandas; use per-room rules if multiple verandas are supported.
        constraints = tuple(
            replace(item, settings={**item.settings, "rules": (*item.settings["rules"], {
                "id": "ma1_veranda_side", "room_types": (RoomType.VERANDA,),
                "match": {"policy": "all"}, "requirement": {"any": (
                    {"side": "left", "coverage": "full_wall"},
                    {"side": "right", "coverage": "full_wall"},
                )},
            })}) if item.key == "exterior_wall_exposure" else item
            for item in constraints
        )
    return replace(profile, hard_constraints=constraints)


def validate_special_shapes(plan, profile, *, tolerance=1e-6):
    """Check the final bounding dimensions, not a rectangular area approximation."""
    use = _aspect(profile)
    if use is None:
        return
    special = use.settings.get(SPECIAL_DIMENSIONS)
    if special is None:
        return
    precision = int(use.settings.get("precision", 1000))
    ratio = special["veranda_ratio"]
    low = round(ratio["min_ratio"] * precision)
    high = round(ratio["max_ratio"] * precision)
    for room in plan.rooms:
        if room.room_type not in (RoomType.GARAGE, RoomType.VERANDA):
            continue
        width, length = _spans(room)
        if room.room_type is RoomType.GARAGE:
            if length + tolerance < special["garage_minimum_length"]:
                raise ValueError(f"Garage {room.id}: post-processing violated minimum length")
        else:
            short, long = sorted((width, length))
            if short <= 0 or long * precision + tolerance < short * low or long * precision > short * high + tolerance:
                raise ValueError(f"Veranda {room.id}: post-processing violated long/short aspect ratio")
