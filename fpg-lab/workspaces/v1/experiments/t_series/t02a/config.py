"""Trial-local settings and immutable input snapshots."""
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from fpg_lab.foundation.configuration import experiment_settings, read_config as read_document

CONFIG_PATH = Path(__file__).with_name("configuration.toml")


@dataclass(frozen=True)
class Settings:
    evaluations: int = 1000
    seconds: float = 60.
    seed: int = 42
    batch_size: int = 16

    def __post_init__(self):
        if type(self.evaluations) is not int or not 1 <= self.evaluations <= 100000:
            raise ValueError("Evaluations must be an integer in 1..100000")
        if type(self.batch_size) is not int or not 1 <= self.batch_size <= 1000:
            raise ValueError("Batch size must be an integer in 1..1000")
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("Seed must be an integer in 0..2**32-1")
        if not isfinite(self.seconds) or self.seconds <= 0:
            raise ValueError("Search time must be positive and finite")


def with_seeding_defaults(config):
    """Add independent trial defaults to an older run-local input draft."""
    if not isinstance(config, dict):
        raise ValueError("Trial configuration must be an object")
    if "seeding" in config:
        return config
    return {**config, "seeding": read_document(CONFIG_PATH)["seeding"]}


def validate_seeding(settings):
    if not isinstance(settings, dict):
        raise ValueError("Seeding settings must be an object")
    percent = settings.get("guided_percent")
    count = settings.get("zone_count_per_axis")
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("Guided seeding percentage must be an integer in 0..100")
    if type(count) is not int or not 1 <= count <= 10:
        raise ValueError("Seeding grid size must be an integer in 1..10")
    zones = settings.get("valid_zones")
    if not isinstance(zones, dict):
        raise ValueError("Seeding zones must be an object keyed by room type")
    for room_type, cells in zones.items():
        if not isinstance(room_type, str) or not room_type or not isinstance(cells, list):
            raise ValueError("Invalid seeding room type or zone list")
        seen = set()
        for cell in cells:
            if (not isinstance(cell, list) or len(cell) != 2
                    or any(type(i) is not int or not 1 <= i <= count for i in cell)):
                raise ValueError(f"Invalid seeding zone for {room_type}: {cell}")
            key = tuple(cell)
            if key in seen:
                raise ValueError(f"Duplicate seeding zone for {room_type}: {cell}")
            seen.add(key)


def read_config(path=None):
    config = with_seeding_defaults(
        experiment_settings(CONFIG_PATH.parent, CONFIG_PATH.name)
        if path is None or Path(path) == CONFIG_PATH else read_document(path)
    )
    validate_config(config)
    return config


def validate_config(config):
    validate_seeding(config["seeding"])
    def weights(mapping, keys):
        if set(mapping) != set(keys) or not all(
            isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) and v>=0
            for v in mapping.values()
        ) or sum(mapping.values()) <= 0:
            raise ValueError(f"Invalid weights; expected {', '.join(keys)}")
    weights(config["critical_weights"], ("boundary","exterior"))
    weights(config["functional_weights"], ("circulation","zone","group_purity","spatial_distribution","relationships"))
    c = config["circulation"]
    weights(c["weights"], ("reachability","distance","crossings","suitability","hallway_efficiency"))
    weights(config["spatial"]["weights"], ("compactness","dead_space","coverage"))
    for k in ("minimum_shared_wall","hallway_area_target"):
        if not isfinite(c[k]) or c[k] <= 0:
            raise ValueError(f"{k} must be positive")
    for k in ("public_crossing_penalty","kitchen_crossing_penalty"):
        if not isfinite(c[k]) or c[k] < 0:
            raise ValueError(f"{k} must be nonnegative")
    search = config["search"]
    weights(search["mutation_weights"], ("swap","move","resize_room","rotate_hallway","resize_hallway","hallway_count","shift"))
    if search["mutation_weights"]["shift"] <= 0:
        raise ValueError("Shift must be enabled so every genome has an applicable mutation")
    for k in ("initial_seeds","descriptor_bins","dimension_step"):
        if type(search[k]) is not int or search[k] < 1:
            raise ValueError(f"{k} must be a positive integer")
    if not 0 <= search["random_fraction"] <= 1 or not 0 < search["offset_step"] <= 1:
        raise ValueError("Invalid random fraction or offset step")
    for rule in config["exterior_rules"]:
        if rule["direction"] not in ("front","back") or type(rule["required_clear_room_count"]) is not int or rule["required_clear_room_count"] < 1:
            raise ValueError("Invalid exterior clearance rule")
    for pref in config["proximity_preferences"].values():
        if not 0 <= pref["preferred_distance"] < pref["zero_score_distance"]:
            raise ValueError("Invalid travel proximity preference")
    prep = config["preprocessing_profile"]["preprocessing"]
    if prep["candidate_search_grid_spacing"] != 10 or prep["hallway_min_width"] != 10:
        raise ValueError("T02A currently requires 10-unit hint spacing and hallway width")
