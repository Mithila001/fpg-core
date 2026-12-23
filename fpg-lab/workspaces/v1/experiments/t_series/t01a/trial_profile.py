"""T01A file-backed profile and trial-only scoring settings."""

import json
from copy import deepcopy
from hashlib import sha256
from math import isfinite
from pathlib import Path

from fpg_core.domain import RoomType

from fpg_lab.foundation.configuration import experiment_settings, read_config

PROFILE_PATH = Path(__file__).with_name("system_configuration.experimental.toml")


def read_profile(path=PROFILE_PATH):
    payload = (experiment_settings(PROFILE_PATH.parent, PROFILE_PATH.name)
               if Path(path) == PROFILE_PATH else read_config(path))
    return payload.get("configuration_data", payload)


def profile_hash(profile):
    return sha256(
        json.dumps(profile, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _room_types(values, label):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError(f"{label} must be a list of room types")
    types = [RoomType(v).value for v in values]
    if len(types) != len(set(types)):
        raise ValueError(f"{label} contains duplicate room types")
    return types


def split_profile(profile):
    """Validate local extensions and keep them out of the shared profile codec."""
    core = deepcopy(profile)
    extras = {}
    for rule in core.get("candidate_scoring", {}).get("evaluator_rules", []):
        settings = rule["settings"]
        if rule["key"] == "spatial_occupancy":
            scale = settings.pop("footprint_area_scale", 1.0)
            if (isinstance(scale, bool) or not isinstance(scale, (int, float))
                    or not isfinite(scale) or not 0 < scale <= 1):
                raise ValueError("footprint_area_scale must be in (0, 1]")
            exempt = _room_types(
                settings.pop("scaling_exempt_room_types", []), "scaling_exempt_room_types"
            )
            extras[rule["key"]] = {
                "footprint_area_scale": float(scale), "scaling_exempt_room_types": exempt,
            }
        elif rule["key"] == "functional_group_purity":
            groups = settings.get("groups", [])
            if not isinstance(groups, list):
                raise ValueError("functional groups must be a list")
            names = set()
            for group in groups:
                name = group["name"]
                if name in names:
                    raise ValueError(f"Duplicate functional group: {name}")
                names.add(name)
                if "acceptable_room_types" in group:
                    allowed = _room_types(group["acceptable_room_types"], "acceptable_room_types")
                    members = _room_types(group["room_types"], "room_types")
                    if set(allowed) & set(members):
                        raise ValueError(f"Group {name}: members cannot also be acceptable intruders")
                    if "hallway" in members:
                        raise ValueError(f"Group {name}: use hallways as acceptable intruders, not members")
            if any("acceptable_room_types" in g for g in groups):
                extras[rule["key"]] = {"groups": deepcopy(groups)}
                for group in groups:
                    group.pop("acceptable_room_types", None)
        elif rule["key"] == "exterior_clearance" and rule["category"] == "critical":
            if rule.get("minimum_score") != 100:
                raise ValueError("Critical exterior clearance requires minimum_score=100")
    return core, extras
