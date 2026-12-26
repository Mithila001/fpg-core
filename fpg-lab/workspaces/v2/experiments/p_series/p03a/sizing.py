"""P-03-A sizing source of truth and adapter to the existing Core schema."""
from copy import deepcopy
from fpg_core.floor_plan_preprocessing import (
    REGULAR_ROOMS,
    SIZE_CATEGORIES,
    SPECIAL_DIMENSIONS,
    SIZING_VERSION,
    compile_generation_sizing,
    compile_sizing,
)

DERIVED_PREPROCESSING = (
    "room_sizes", "default_room_size", "room_size_strategy", "size_normalization_exclusions",
    "hallway_min_width", "hallway_max_width", "hallway_area_buffer", "garage_minimum_length",
)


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
    local = payload["ma2"]
    return compile_generation_sizing(payload, local)
