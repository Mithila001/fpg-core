"""Candidate validation and shared circle/capsule geometry."""

from dataclasses import dataclass
from math import isfinite, pi, sqrt
from random import Random

from shapely.geometry import LineString, Point, box

from .settings import read_settings, system_settings


@dataclass(frozen=True)
class Footprint:
    room_id: str
    room_type: str
    x: float
    y: float
    nominal_area: float
    shape: object
    axis: object
    radius: float
    orientation: str | None


def eligible_hallway_lengths(room, size, settings):
    return [length for length in settings["geometry"]["hallway_lengths"][size]
            if length >= room.size.min_width and
            room.size.min_area <= length * room.size.min_width <= room.size.max_area]


def initial_candidate(spec, settings=None):
    settings = read_settings() if settings is None else settings
    count = len(spec.rooms)
    columns = max(1, int(count ** .5))
    rows = (count + columns - 1) // columns
    result = []
    for i, room in enumerate(spec.rooms):
        entry = {"room_id": str(room.id), "x": (i % columns + .5) * spec.floor.width / columns,
                 "y": (i // columns + .5) * spec.floor.length / rows}
        if room.room_type.value == "hallway":
            eligible = eligible_hallway_lengths(room, spec.size, settings)
            if not eligible:
                raise ValueError(f"No configured hallway length fits {room.id}")
            entry.update(orientation="horizontal", length=eligible[0])
        elif room.room_type.value == "veranda":
            entry["orientation"] = "horizontal"
        result.append(entry)
    return result


def random_candidate(spec, candidate, seed):
    rng = Random(seed)
    points = candidate["points"] if isinstance(candidate, dict) else candidate
    arranged = [
        {**entry, "x": rng.uniform(0, spec.floor.width),
         "y": rng.uniform(0, spec.floor.length)}
        for entry in points
    ]
    return {**candidate, "points": arranged} if isinstance(candidate, dict) else arranged


def footprints(spec, candidate, size, settings=None, *, fixed_reserve=None):
    settings = read_settings() if settings is None else settings
    geometry = settings["geometry"]
    system = system_settings()
    aspect = next(c for c in system["floor_plan_solver"]["initial"]["hard_constraints"]
                  if c["key"] == "aspect_ratio")["settings"]
    choices = geometry["hallway_lengths"]
    if size not in choices:
        raise ValueError("Invalid house size")
    ids = [str(room.id) for room in spec.rooms]
    by_id = {}
    for entry in candidate:
        if not isinstance(entry, dict):
            raise ValueError("Each candidate point must be an object")
        room_id = entry.get("room_id")
        if not isinstance(room_id, str) or not room_id:
            raise ValueError("Each candidate point needs a room identity")
        if room_id in by_id:
            raise ValueError(f"Duplicate room identity: {room_id}")
        by_id[room_id] = entry
    if set(by_id) != set(ids):
        raise ValueError("Candidate identities do not match the prepared specification")
    halls = [r for r in spec.rooms if r.room_type.value == "hallway"]
    reserve = 0
    for room in halls:
        entry = by_id[str(room.id)]
        length = entry.get("length")
        if (type(length) is not int or length not in choices[size]
                or length < room.size.min_width
                or not room.size.min_area <= length * room.size.min_width <= room.size.max_area):
            raise ValueError(f"Invalid hallway length for {room.id}")
        reserve += length * room.size.min_width
    ordinary = [r for r in spec.rooms if r not in halls]
    available = spec.floor.width * spec.floor.length - reserve
    minimum = sum(r.size.min_area for r in ordinary)
    expansion = sum(r.size.max_area - r.size.min_area for r in ordinary)
    sizing_area = available if fixed_reserve is None else spec.floor.width * spec.floor.length - fixed_reserve
    factor = min(1, max(0, (sizing_area - minimum) / expansion)) if expansion else 0
    result = []
    for room in spec.rooms:
        entry = by_id[str(room.id)]
        x, y = entry.get("x"), entry.get("y")
        if (not isinstance(x, (int, float)) or isinstance(x, bool)
                or not isinstance(y, (int, float)) or isinstance(y, bool)
                or not isfinite(x) or not isfinite(y)):
            raise ValueError(f"Invalid coordinates for {room.id}")
        if not 0 <= x <= spec.floor.width or not 0 <= y <= spec.floor.length:
            raise ValueError(f"Center outside floor for {room.id}")
        kind = room.room_type.value
        orientation = entry.get("orientation")
        allowed = {"room_id", "x", "y"}
        if kind in ("garage", "veranda", "hallway"):
            allowed.add("orientation")
        if kind == "hallway":
            allowed.add("length")
        if set(entry) - allowed:
            raise ValueError(f"Unexpected candidate fields for {room.id}")
        area = room.size.min_area + factor * (room.size.max_area - room.size.min_area)
        if kind == "hallway":
            if orientation not in ("horizontal", "vertical"):
                raise ValueError(f"Invalid hallway orientation for {room.id}")
            width, length = room.size.min_width, entry["length"]
            area = width * length
        elif kind in ("garage", "veranda"):
            if kind == "garage":
                if orientation not in (None, "vertical"):
                    raise ValueError("Garage must be vertical")
                orientation = "vertical"
                minimum_length = aspect["ma1_special_dimensions"]["garage_minimum_length"]
                ratios = aspect["overrides"]["garage"]
                low = max(room.size.min_width, sqrt(area * ratios["min_ratio"]))
                high = min(room.size.max_width, sqrt(area * ratios["max_ratio"]), area / minimum_length)
                if low > high + geometry["tolerance"]:
                    raise ValueError(f"Garage nominal dimensions cannot satisfy the prepared specification: {room.id}")
                width = max(low, min(high, sqrt(area * geometry["garage_ratio"])))
                length = area / width
            else:
                if orientation not in ("horizontal", "vertical"):
                    raise ValueError(f"Invalid veranda orientation for {room.id}")
                ratio = aspect["ma1_special_dimensions"]["veranda_ratio"]
                low = max(room.size.min_width, sqrt(area / ratio["max_ratio"]))
                high = min(room.size.max_width, sqrt(area / ratio["min_ratio"]))
                if low > high + geometry["tolerance"]:
                    raise ValueError(f"Veranda nominal dimensions cannot satisfy the prepared specification: {room.id}")
                width = max(low, min(high, sqrt(area / geometry["veranda_ratio"])))
                length = area / width
            capsule_area = width * (length - width) + pi * (width / 2) ** 2
            scale = sqrt(geometry["area_scale"] * area / capsule_area)
            width, length = width * scale, length * scale
        else:
            if orientation is not None or "length" in entry:
                raise ValueError(f"Unexpected geometry parameter for {room.id}")
            radius = sqrt(geometry["area_scale"] * area / pi)
            axis = Point(x, y)
            result.append(Footprint(str(room.id), kind, x, y, area,
                                    axis.buffer(radius, quad_segs=geometry["quad_segs"]), axis, radius, None))
            continue
        radius = width / 2
        half = max(0, (length - width) / 2)
        points = [(x - half, y), (x + half, y)] if orientation == "horizontal" else [
            (x, y - half), (x, y + half)]
        axis = LineString(points) if half else Point(x, y)
        result.append(Footprint(str(room.id), kind, x, y, area,
                                axis.buffer(radius, quad_segs=geometry["quad_segs"]), axis, radius, orientation))
    return result, max(0, minimum - available)


def floor_shape(spec):
    return box(0, 0, spec.floor.width, spec.floor.length)
