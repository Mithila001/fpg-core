"""Read the experiment's committed settings."""

import json
from math import isfinite
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read_settings():
    value = json.loads((ROOT / "configuration.json").read_text(encoding="utf-8"))
    validate_settings(value)
    return value


def system_settings():
    return json.loads((ROOT / "system_configuration.json").read_text(encoding="utf-8"))


def validate_settings(settings):
    def finite_values(value):
        if isinstance(value, dict):
            for item in value.values():
                finite_values(item)
        elif isinstance(value, list):
            for item in value:
                finite_values(item)
        elif isinstance(value, float) and not isfinite(value):
            raise ValueError("Settings must contain finite numbers")
    finite_values(settings)
    weights = settings["weights"]
    required = {"zone", "clearance", "occupancy", "distribution", "purity",
                "proximity", "adjacency", "circulation", "traffic"}
    if set(weights) != required:
        raise ValueError("Scoring weights must name all nine evaluators")
    for name, pair in weights.items():
        if len(pair) != 2 or any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in pair):
            raise ValueError(f"Invalid evaluator weights for {name}")
    if [sum(value[i] for value in weights.values()) for i in (0, 1)] != [60, 40]:
        raise ValueError("Critical and functional weights must sum to 60 and 40")
    count = settings["hallway_count"]
    if any(type(count[k]) is not int for k in ("min", "max")) or not 0 <= count["min"] <= count["max"] <= 10:
        raise ValueError("Invalid hallway count range")
    for row in settings["proximity"]:
        if (row["zero"] <= row["preferred"] or row["weight"] < 0
                or row.get("mode", "one_to_one") not in ("one_to_one", "one_to_many")):
            raise ValueError("Invalid proximity rule")
    connection = settings["connection"]
    if not 0 <= connection["preferred_gap"] < connection["zero_gap"]:
        raise ValueError("Invalid connection thresholds")
    if not 0 <= connection["maximum_obstruction"] <= 1:
        raise ValueError("Invalid connection geometry")
    geometry = settings["geometry"]
    if (not 0 < geometry["area_scale"] <= 1 or geometry["tolerance"] <= 0
            or type(geometry["quad_segs"]) is not int or geometry["quad_segs"] < 4):
        raise ValueError("Invalid footprint geometry settings")
    for category in ("small", "medium", "large"):
        lengths = geometry["hallway_lengths"][category]
        if not lengths or any(type(v) is not int or v <= 0 or v % 10 for v in lengths):
            raise ValueError(f"Invalid hallway lengths for {category}")
    distribution = settings["distribution"]
    if (distribution["spacing"] <= 0 or type(distribution["max_samples"]) is not int
            or distribution["max_samples"] < 1 or distribution["gap_preferred"] >= distribution["gap_zero"]
            or distribution["deep_distance"] < 0 or distribution["deep_ratio_zero"] <= 0):
        raise ValueError("Invalid distribution settings")
    occupancy = settings["occupancy"]
    if any(occupancy[key] < 0 for key in ("overlap_multiplier", "overflow_multiplier",
                                           "overlap_tolerance", "overflow_tolerance")):
        raise ValueError("Invalid occupancy settings")
    for route in settings["circulation"]["routes"]:
        if len(route) != 6 or route[2] not in ("public", "private") or route[3] < 0 or route[4] <= route[3] or route[5] <= 0:
            raise ValueError("Invalid circulation route")
    circulation = settings["circulation"]
    if (circulation["hallway_spacing"] <= 0 or circulation["detour_preferred"] >= circulation["detour_zero"]
            or circulation["distance_weight"] < 0 or circulation["detour_weight"] < 0
            or circulation["distance_weight"] + circulation["detour_weight"] <= 0):
        raise ValueError("Invalid circulation settings")
    def weight_vector(values):
        return all(type(v) in (int, float) and isfinite(v) and v >= 0 for v in values) and sum(values) > 0
    for name, vector in (
        ("clearance critical", settings["clearance"]["critical_weights"]),
        ("clearance functional", settings["clearance"]["functional_weights"]),
        ("circulation critical", circulation["critical_weights"]),
        ("adjacency", list(settings["adjacency_weights"].values())),
        ("purity groups", [group["weight"] for group in settings["purity"]["groups"]]),
        ("occupancy", [settings["occupancy"]["mean_weight"], settings["occupancy"]["worst_weight"]]),
        ("distribution", [distribution["gap_weight"], distribution["deep_weight"]]),
        ("traffic", [settings["traffic"]["separation_weight"], settings["traffic"]["utilization_weight"],
                     settings["traffic"]["area_weight"]]),
    ):
        if not weight_vector(vector):
            raise ValueError(f"Invalid {name} weights")
    if (len(settings["clearance"]["critical_weights"]) != 5
            or len(settings["clearance"]["functional_weights"]) != 4
            or len(circulation["critical_weights"]) != 4):
        raise ValueError("Incorrect number of component weights")
    rear_count = settings["clearance"]["rear_required_count"]
    if type(rear_count) is not int or rear_count < 1:
        raise ValueError("Rear exposure count must be a positive integer")
    if settings["traffic"]["area_preferred"] >= settings["traffic"]["area_zero"]:
        raise ValueError("Invalid traffic area thresholds")
