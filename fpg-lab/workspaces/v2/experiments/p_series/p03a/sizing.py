"""P-03-A sizing source of truth and adapter to the existing Core schema."""
from copy import deepcopy
from math import isfinite, isqrt, sqrt

SIZING_VERSION = 3
SPECIAL_DIMENSIONS = "ma1_special_dimensions"
SIZE_CATEGORIES = ("small", "medium", "large")
REGULAR_ROOMS = ("bedroom", "living_room", "dining_room", "kitchen", "bathroom", "attached_bathroom")
DERIVED_PREPROCESSING = (
    "room_sizes", "default_room_size", "room_size_strategy", "size_normalization_exclusions",
    "hallway_min_width", "hallway_area_buffer",
)


def _object(value, keys, name):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"{name} must contain exactly: {', '.join(keys)}")
    return value


def _positive_integer(value, name):
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive whole project-unit value")
    return value


def _ratio(value, name, *, minimum=0):
    _object(value, ("min", "max"), name)
    lo, hi = value["min"], value["max"]
    if any(type(v) not in (int, float) or not isfinite(v) or v <= 0 for v in (lo, hi)):
        raise ValueError(f"{name} must contain positive finite ratios")
    if lo < minimum or hi < lo:
        raise ValueError(f"{name} has an invalid ratio range")
    return {"min_ratio": lo, "max_ratio": hi}


def _rows(room_type, sizes, width, *, length=None, axis_width=False, elongation=1, legacy=False):
    _object(sizes, SIZE_CATEGORIES, f"{room_type}.sizes")
    result = []
    previous_max = None
    for category in SIZE_CATEGORIES:
        variant = sizes[category]
        label = f"{room_type}.sizes.{category}"
        if isinstance(variant, dict):
            limits = _object(variant, ("min_width", "max_width", "min_area", "max_area"), label)
            if any(type(v) not in (int, float) or not isfinite(v) or v <= 0 for v in limits.values()):
                raise ValueError(f"{label} must contain positive finite limits")
            minimum = limits["min_width"]
            lo, hi = limits["min_area"], limits["max_area"]
            if (minimum > limits["max_width"]
                    or hi < max(minimum * max(minimum, length or minimum),
                                minimum * minimum * elongation)):
                raise ValueError(f"{label} cannot fit its minimum dimensions")
        else:
            if width is None or not isinstance(variant, list) or len(variant) != 2:
                raise ValueError(f"{label} must define width and area limits")
            lo, hi = (_positive_integer(v, label) for v in variant)
        if lo > hi or (previous_max is not None and lo < previous_max):
            raise ValueError(f"{label} must be ordered and not overlap the previous category")
        previous_max = hi
        if isinstance(variant, dict):
            result.append({"room_type": room_type, "size": category, **limits})
            continue
        # Core enforces the minimum width on both axes. Account for that in floor
        # sizing as well (e.g. 1.5 x 1.5 m is already 2.25 m²).
        min_area = max(lo, width * (length or width), width * width * elongation)
        if min_area > hi:
            raise ValueError(f"{label} cannot fit its minimum dimensions")
        # For ANY-axis rooms, the shorter side cannot exceed sqrt(area).
        # Garage/veranda currently use a fixed X width in Core. Do not impose
        # the short-side cap on that axis; derive a safe bound from area.
        if legacy:
            max_width = hi // (length or width) if axis_width else isqrt(hi)
        else:
            # A continuous bound is safe at any solver coordinate scale.
            # Core rounds it down to its integer grid during model preparation.
            max_width = hi / (length or width) if axis_width else sqrt(hi / elongation)
        result.append({
            "room_type": room_type, "size": category,
            "min_width": width, "max_width": max_width,
            "min_area": min_area, "max_area": hi,
        })
    return result


def _shared_width(room, name, key, *other_keys):
    # Older P03A profiles used one width and area pairs. Explicit rows have
    # one source of truth and are compiled without deriving either bound.
    keys = (*other_keys, "sizes")
    if not isinstance(room, dict) or key not in room:
        _object(room, keys, name)
        return None
    _object(room, (*keys, key), name)
    sizes = _object(room["sizes"], SIZE_CATEGORIES, f"{name}.sizes")
    if any(isinstance(variant, dict) for variant in sizes.values()):
        raise ValueError(f"{name} cannot combine {key} with explicit size limits")
    return _positive_integer(room[key], f"{name}.{key}")


def compile_sizing(sizing, *, legacy=False):
    """Validate area/shape ranges and emit existing Core size references.

    The legacy branch is only for replaying phase 1/2 snapshots.
    """
    _object(sizing, ("regular_rooms", "special_rooms"), "room_sizing")
    regular = _object(sizing["regular_rooms"], REGULAR_ROOMS, "regular_rooms")
    special = _object(sizing["special_rooms"], ("garage", "veranda", "hallway"), "special_rooms")
    rows, ratios = [], {}
    for name, room in regular.items():
        width = _shared_width(room, name, "minimum_width", "aspect_ratio")
        ratios[name] = _ratio(room["aspect_ratio"], f"{name}.aspect_ratio")
        ratio = ratios[name]
        elongation = 1 if legacy else max(1, ratio["min_ratio"], 1 / ratio["max_ratio"])
        rows.extend(_rows(name, room["sizes"], width, elongation=elongation, legacy=legacy))

    garage = special["garage"]
    width = _shared_width(garage, "garage", "minimum_width", "minimum_length")
    length = _positive_integer(garage["minimum_length"], "garage.minimum_length")
    if width is not None and length < width:
        raise ValueError("garage.minimum_length must be at least its minimum_width")
    rows.extend(_rows("garage", garage["sizes"], width, length=length, axis_width=True, legacy=legacy))

    veranda = special["veranda"]
    depth = _shared_width(veranda, "veranda", "minimum_depth", "long_to_short_ratio")
    ratios["veranda"] = _ratio(veranda["long_to_short_ratio"], "veranda.long_to_short_ratio", minimum=1)
    rows.extend(_rows(
        "veranda", veranda["sizes"], depth, axis_width=legacy,
        elongation=1 if legacy else ratios["veranda"]["min_ratio"], legacy=legacy,
    ))

    hall = special["hallway"]
    categorized = isinstance(hall, dict) and "sizes" in hall
    _object(hall, ("minimum_width", "maximum_width", "minimum_area",
                   "sizes" if categorized else "average_area"), "hallway")
    for key in ("minimum_width", "maximum_width"):
        _positive_integer(hall[key], f"hallway.{key}")
    for key in (("minimum_area",) if categorized else ("minimum_area", "average_area")):
        area = hall[key]
        if type(area) not in (int, float) or not isfinite(area) or area <= 0:
            raise ValueError(f"hallway.{key} must be positive and finite")
    if not 10 <= hall["minimum_width"] <= hall["maximum_width"]:
        raise ValueError("Hallway width limits must satisfy 10 <= minimum <= maximum")
    if categorized:
        _object(hall["sizes"], SIZE_CATEGORIES, "hallway.sizes")
        previous = 0
        for category in SIZE_CATEGORIES:
            row = _object(hall["sizes"][category], ("maximum_length",), f"hallway.sizes.{category}")
            length = _positive_integer(row["maximum_length"], f"hallway.sizes.{category}.maximum_length")
            if (length < hall["maximum_width"] or length < previous
                    or length * hall["maximum_width"] < hall["minimum_area"]):
                raise ValueError(f"Invalid hallway length/area for {category}")
            previous = length
    return rows, ratios, hall


def without_derived_fields(payload):
    """Keep only editable P-03-A settings; the Core bridge is regenerated."""
    result = deepcopy(payload)
    for key in DERIVED_PREPROCESSING:
        result["preprocessing"].pop(key, None)
    result["ma2"].pop("average_hallway_area", None)
    for stage in result["floor_plan_solver"].values():
        for constraint in stage["hard_constraints"]:
            if constraint["key"] == "aspect_ratio":
                constraint["settings"].pop(SPECIAL_DIMENSIONS, None)
                overrides = constraint["settings"].get("overrides", {})
                for name in (*REGULAR_ROOMS, "veranda"):
                    overrides.pop(name, None)
            elif constraint["key"] == "hallway_dimensions":
                for key in ("minimum_width", "maximum_width"):
                    constraint["settings"].pop(key, None)
    return result


def compile_profile(payload):
    """Produce a separate legacy-compatible Core document, never mutate the local profile."""
    local = payload["ma2"]
    version = local.get("room_sizing_version", 1)
    if type(version) is not int or version not in (1, 2, SIZING_VERSION):
        raise ValueError("Unsupported P-03-A room sizing version")
    legacy = version == 1
    rows, ratios, hall = compile_sizing(local["room_sizing"], legacy=legacy)
    if version == SIZING_VERSION:
        if "sizes" not in hall:
            raise ValueError("Current P-03-A hallway sizing requires size categories")
        if payload["preprocessing"].get("required_area_buffer") is None:
            raise ValueError("P-03-A requires a nonnegative required_area_buffer")
        if "minimum_coverage_ratio" not in local:
            raise ValueError("P-03-A requires minimum_coverage_ratio")
    result = deepcopy(payload)
    result["preprocessing"].update(
        room_sizes=rows, default_room_size="medium", room_size_strategy="majority",
        size_normalization_exclusions=["hallway"], hallway_min_width=hall["minimum_width"],
        hallway_area_buffer=hall["minimum_area"],
    )
    for stage in result["floor_plan_solver"].values():
        constraints = {item["key"]: item for item in stage["hard_constraints"]}
        if not {"aspect_ratio", "hallway_dimensions"} <= constraints.keys():
            raise ValueError("P-03-A requires aspect ratio and hallway dimension constraints in every stage")
        aspect = constraints["aspect_ratio"]["settings"]
        aspect.setdefault("overrides", {}).update(ratios)
        aspect.pop(SPECIAL_DIMENSIONS, None)
        if not legacy:
            garage = local["room_sizing"]["special_rooms"]["garage"]
            aspect[SPECIAL_DIMENSIONS] = {
                "garage_minimum_length": garage["minimum_length"],
                "veranda_ratio": ratios["veranda"],
                "side_exposure": local.get("veranda_side_exposure", False),
            }
            # Do not let a stale exclusion silently disable the new special rules.
            aspect["excluded_room_types"] = [
                name for name in aspect.get("excluded_room_types", [])
                if name not in (*REGULAR_ROOMS, "garage", "veranda")
            ]
        constraints["hallway_dimensions"]["settings"].update(
            minimum_width=hall["minimum_width"], maximum_width=hall["maximum_width"],
        )
    return result
