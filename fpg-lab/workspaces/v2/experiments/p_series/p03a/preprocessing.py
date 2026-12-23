"""Prepare generation specifications with the caller's resolved configuration."""
from dataclasses import replace
from math import isfinite
from random import Random

from fpg_core.domain import RoomType
from fpg_core.floor_plan_preprocessing import calculate_coverage
from fpg_lab.foundation.serialization import to_jsonable
from .presets import core_request, validate_preset
from infrastructure.core_integration.adapter import FpgCoreAdapter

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
    settings = payload.get("ma2")
    if not isinstance(settings, dict):
        raise ValueError("Missing P-03-A coverage settings")
    ratio = settings.get("minimum_coverage_ratio")
    if type(ratio) not in (int, float) or not isfinite(ratio) or not 0 <= ratio <= 1:
        raise ValueError("Minimum coverage ratio must be between 0 and 1")
    return {"minimum_coverage_ratio": ratio}


def hallway_widths(profile):
    use = next((item for item in profile.hard_constraints if item.key == "hallway_dimensions"), None)
    if use is None:
        raise ValueError("P-03-A requires the hallway dimensions constraint")
    minimum, maximum = use.settings.get("minimum_width", 10), use.settings.get("maximum_width", 20)
    if type(minimum) is not int or type(maximum) is not int or not 10 <= minimum <= maximum:
        raise ValueError("Hallway width limits must be whole units with 10 <= minimum <= maximum")
    return minimum, maximum


def prepare_input(config, request, hallway_count, settings, *, debug=True):
    hallway_selection("fixed", hallway_count, None, None, None)
    request = validate_preset(request)
    policy = config.preprocessing
    policy = replace(policy, max_hallway_room_count=hallway_count)
    prepared = FpgCoreAdapter(replace(config, preprocessing=policy)).preprocess(core_request(request), debug=debug)
    spec = prepared.result.generation_spec
    if sum(room.room_type is RoomType.HALLWAY for room in spec.rooms) != hallway_count:
        raise ValueError("Preprocessing returned an unexpected hallway count")
    coverage = calculate_coverage(spec, settings)
    if policy.required_area_buffer is not None:
        coverage.update(required_area_buffer=policy.required_area_buffer,
                        floor_area_buffer=policy.floor_area_buffer)
    return request, spec, coverage, to_jsonable(prepared.details)
