"""Adapt existing preprocessing to a single, hint-free M-A-1 generation request."""
from dataclasses import replace
from math import isfinite
from random import Random

from fpg_core.domain import ConstraintStrength, MatchPolicy, RoomType, RoomWidthAxis
from fpg_core.floor_plan_solver import HardConstraintUse
from fpg_lab.core.serialization import to_jsonable
from .presets import core_request, validate_preset
from .sizing import SPECIAL_DIMENSIONS
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter

MAX_HALLWAYS = 10


def hallway_selection(mode, fixed, minimum, maximum, seed):
    def check(value):
        if type(value) is not int or not 1 <= value <= MAX_HALLWAYS:
            raise ValueError("Hallway counts must be integers from 1 to 10")
        return value

    if mode == "fixed":
        return check(fixed)
    if mode not in ("random", "solver"):
        raise ValueError("Hallway mode must be fixed, random or solver")
    minimum, maximum = check(minimum), check(maximum)
    if minimum > maximum:
        raise ValueError("Minimum hallway count cannot exceed maximum")
    return maximum if mode == "solver" else Random(seed).randint(minimum, maximum)


def coverage_settings(payload):
    settings = payload.get("ma1")
    if not isinstance(settings, dict):
        raise ValueError("Missing M-A-1 coverage settings")
    if "minimum_coverage_ratio" in settings:
        ratio = settings["minimum_coverage_ratio"]
        if type(ratio) not in (int, float) or not isfinite(ratio) or not 0 <= ratio <= 1:
            raise ValueError("Minimum coverage ratio must be between 0 and 1")
        return {"minimum_coverage_ratio": ratio}
    if "room_sizing" in settings:
        area = settings["room_sizing"]["special_rooms"]["hallway"]["average_area"]
    else:
        area = settings.get("average_hallway_area")
    reduction = settings.get("coverage_reduction_percentage_points")
    if type(area) not in (int, float) or not isfinite(area) or area <= 0:
        raise ValueError("Average hallway area must be positive and finite")
    if type(reduction) not in (int, float) or not isfinite(reduction) or not 0 <= reduction <= 100:
        raise ValueError("Coverage reduction must be between 0 and 100 percentage points")
    return {"average_hallway_area": area, "coverage_reduction_percentage_points": reduction}


def hallway_widths(profile):
    use = next((item for item in profile.hard_constraints if item.key == "hallway_dimensions"), None)
    if use is None:
        raise ValueError("M-A-1 requires the hallway dimensions constraint")
    minimum, maximum = use.settings.get("minimum_width", 10), use.settings.get("maximum_width", 20)
    if type(minimum) is not int or type(maximum) is not int or not 10 <= minimum <= maximum:
        raise ValueError("Hallway width limits must be whole units with 10 <= minimum <= maximum")
    return minimum, maximum


def calculate_coverage(spec, settings):
    halls = sum(room.room_type is RoomType.HALLWAY for room in spec.rooms)
    floor_area = spec.floor.width * spec.floor.length
    room_maximum = sum(room.size.max_area for room in spec.rooms if room.room_type is not RoomType.HALLWAY)
    if "minimum_coverage_ratio" in settings:
        return {
            "floor_area": floor_area,
            "non_hallway_maximum_area": room_maximum,
            "hallway_count": halls,
            "minimum_ratio": settings["minimum_coverage_ratio"],
            "is_estimate": False,
        }
    estimated = room_maximum + halls * settings["average_hallway_area"]
    ratio = min(1.0, estimated / floor_area)
    minimum = round(max(0.0, ratio - settings["coverage_reduction_percentage_points"] / 100), 12)
    return {
        "floor_area": floor_area,
        "non_hallway_maximum_area": room_maximum,
        "hallway_count": halls,
        "estimated_hallway_area": halls * settings["average_hallway_area"],
        "estimated_maximum_area": estimated,
        "estimated_maximum_ratio": ratio,
        "reduction_percentage_points": settings["coverage_reduction_percentage_points"],
        "minimum_ratio": minimum,
        "is_estimate": True,
    }


def prepare_input(config, request, hallway_count, settings, *, maximum_length=None):
    request = validate_preset(request)
    policy = config.preprocessing
    minimum, maximum = hallway_widths(config.floor_plan_solver.initial)
    # In solver mode this is the candidate count, not the final inventory.
    references = tuple(
        replace(rule, required=False)
        if rule.source_room_type is RoomType.GARAGE and rule.match_policy is MatchPolicy.OR
        else replace(rule, match_policy=MatchPolicy.OR)
        if rule.source_room_type is RoomType.BATHROOM and RoomType.HALLWAY in rule.target_room_types
        else rule
        for rule in policy.room_relations
        if not (
            rule.strength is ConstraintStrength.HARD
            and rule.source_room_type in (RoomType.KITCHEN, RoomType.DINING_ROOM)
        )
    )
    policy = replace(
        policy, max_hallway_room_count=hallway_count, hallway_min_width=minimum,
        room_relations=references,
    )
    prepared = FpgCoreAdapter(replace(config, preprocessing=policy)).preprocess(core_request(request), debug=True)
    spec = prepared.result.generation_spec
    # The legacy preprocessor derives a narrower hallway max-width from the
    # area buffer. Override only the M-A-1 solver-facing specification.
    spec = replace(spec, rooms=tuple(
        replace(room, size=replace(room.size, min_width=minimum, max_width=maximum,
                                   max_area=min(room.size.max_area, maximum * maximum_length)
                                   if maximum_length is not None else room.size.max_area))
        if room.room_type is RoomType.HALLWAY else room for room in spec.rooms
    ))
    aspect = next(use for use in config.floor_plan_solver.initial.hard_constraints
                  if use.key == "aspect_ratio")
    special = aspect.settings.get(SPECIAL_DIMENSIONS)
    if special is not None:
        # The shared preprocessor historically fixes veranda width to X.
        # With the symmetric shape policy its width means the shorter side.
        spec = replace(spec, rooms=tuple(
            replace(room, size=replace(room.size, width_axis=RoomWidthAxis.ANY))
            if room.room_type is RoomType.VERANDA else room for room in spec.rooms
        ))
        if any(room.room_type is RoomType.GARAGE for room in spec.rooms):
            if spec.floor.length < special["garage_minimum_length"]:
                raise ValueError("Selected floor is shorter than the required garage length")
    if sum(room.room_type is RoomType.HALLWAY for room in spec.rooms) != hallway_count:
        raise ValueError("Preprocessing returned an unexpected hallway count")
    coverage = calculate_coverage(spec, settings)
    if policy.required_area_buffer is not None:
        coverage.update(required_area_buffer=policy.required_area_buffer,
                        floor_area_buffer=policy.floor_area_buffer)
    return request, spec, coverage, to_jsonable(prepared.details)


def with_coverage(profile, ratio):
    return profile.with_hard_constraints(HardConstraintUse("minimum_coverage", {"ratio": ratio}))

def with_hallway_length(profile, maximum_length):
    if maximum_length is None:
        return profile
    use = next(item for item in profile.hard_constraints if item.key == "hallway_dimensions")
    return profile.with_hard_constraints(HardConstraintUse(use.key, {
        **use.settings, "maximum_length": maximum_length,
    }))
