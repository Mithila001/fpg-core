"""Strict TOML policy loading and deterministic immutable snapshots."""

from __future__ import annotations

import hashlib
import json
import math
import tomllib
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon as ShapelyPolygon

from .contracts import MAX_DOCUMENT_BYTES, ContractError, _id, _number
from .domain import Policy, Polygon2, Requirements, RoomType, freeze
from .rule_registry import CRITICAL_IDS as _CRITICAL_IDS, QUALITY_IDS as _QUALITY_IDS

ROOMS = ("bedroom", "bathroom", "attached_bathroom", "living_room", "kitchen", "dining_room", "garage", "veranda")
SIZES = ("small", "medium", "large")
QUALITY_IDS = frozenset(_QUALITY_IDS)
QUALITY_FIELDS = {
    "SH-01": {"enabled", "weight", "preferred_aspect", "zero_aspect", "room_types"},
    "SH-02": {"enabled", "weight", "preferred_depth_width", "zero_depth_width", "worst_branch_weight", "room_types"},
    "SH-03": {"enabled", "weight", "short_wall_length", "preferred_short_perimeter_share", "zero_short_perimeter_share", "room_types"},
    "SH-04": {"enabled", "weight", "zero_usable_share", "preferred_usable_share", "room_types"},
    "SI-01": {"enabled", "weight", "lower_zero_factor", "upper_zero_factor", "preferred_area_bands"},
    "SI-02": {"enabled", "weight", "full_penalty_ratio_delta", "relations"},
    "SI-03": {"enabled", "weight", "bedroom", "bathroom", "attached_bathroom"},
    "FP-03": {"enabled", "weight", "reference_span", "preferred_excess_turns", "zero_excess_turns", "short_step_length", "significant_step"},
    "FP-04": {"enabled", "weight", "preferred_perimeter_ratio", "zero_perimeter_ratio"},
    "FP-05": {"enabled", "weight", "preferred_recess_ratio", "preferred_pocket_share", "zero_pocket_share"},
    "UT-02": {"enabled", "weight", "preferred_hallway_living_ratio", "zero_hallway_living_ratio"},
    "UT-03": {"enabled", "weight", "preferred_min_share", "preferred_max_share", "zero_below_share", "zero_above_share"},
    "EX-03": {"enabled", "weight", "preferred_rear_length", "zero_rear_length", "eligible_types"},
    "PL-01": {"enabled", "weight", "living_room", "veranda", "garage"},
    "PL-02": {"enabled", "weight", "zero_rear_share", "preferred_rear_share"},
    "PL-03": {"enabled", "weight", "preferred_bathroom_setback", "preferred_dining_exposure", "bathroom_weight", "dining_weight"},
    "OP-08": {"enabled", "weight", "hallway_min_exterior_exposure", "preferred_total_window_width"},
    "OP-09": {"enabled", "weight", "clearance_weight", "remaining_wall_weight", "zero_remaining_wall_share", "preferred_remaining_wall_share", "preferred_end_clearance"},
    "OP-10": {"enabled", "weight", "preferred_redundant_share", "zero_redundant_share"},
    "OP-11": {"enabled", "weight", "zero_passage_width", "preferred_passage_width"},
    "OP-12": {"enabled", "weight", "preferred_main_setback", "zero_main_setback", "non_approach_cap", "preferred_service_route", "zero_service_route", "service_orientation_weight", "main_weight", "service_weight"},
    "CI-06": {"enabled", "weight", "distance_weight", "detour_weight", "preferred_detour", "zero_detour", "routes"},
    "CI-07": {"enabled", "weight", "preferred_unserved_share", "zero_unserved_share"},
    "CI-08": {"enabled", "weight", "intermediate_room_penalties"},
    "RE-01": {"enabled", "weight", "preferred_distance", "zero_distance"},
    "RE-02": {"enabled", "weight", "communal", "bedrooms"},
    "RE-03": {"enabled", "weight", "veranda_living", "garage_living", "garage_kitchen", "garage_veranda"},
}


def _keys(obj: Any, expected: set[str], path: str, *, required: set[str] | None = None) -> dict:
    if not isinstance(obj, dict):
        raise ContractError(f"policy {path} must be a TOML table")
    extra = set(obj) - expected
    missing = (required or set()) - set(obj)
    if extra or missing:
        details = []
        if extra:
            details.append("unsupported " + ", ".join(sorted(extra)))
        if missing:
            details.append("missing " + ", ".join(sorted(missing)))
        raise ContractError(f"policy {path}: {'; '.join(details)}")
    return obj


def _positive_number(value: Any, path: str, *, zero: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ContractError(f"policy {path} must be a finite number")
    if value < 0 or (value == 0 and not zero):
        raise ContractError(f"policy {path} must be {'nonnegative' if zero else 'positive'}")


def _validate(data: dict) -> str:
    _keys(data, {"schema_version", "profile_id", "project_units_per_meter", "numeric", "inventory", "room_sizes", "rules", "openings", "scoring", "evaluation"}, "root", required={"schema_version", "profile_id", "project_units_per_meter", "numeric", "inventory", "room_sizes", "rules", "openings", "scoring", "evaluation"})
    if type(data["schema_version"]) is not int or data["schema_version"] != 2:
        raise ContractError("policy schema_version must be integer 2")
    if not isinstance(data["profile_id"], str) or not data["profile_id"]:
        raise ContractError("policy profile_id must be a nonempty string")
    if type(data["project_units_per_meter"]) is not int or data["project_units_per_meter"] != 10:
        raise ContractError("policy project_units_per_meter must be 10")
    evaluation = _keys(data["evaluation"], {"critical_score_ceiling", "critical_weights"}, "evaluation", required={"critical_score_ceiling", "critical_weights"})
    _positive_number(evaluation["critical_score_ceiling"], "evaluation.critical_score_ceiling")
    if evaluation["critical_score_ceiling"] >= 100:
        raise ContractError("policy evaluation.critical_score_ceiling must be less than 100")
    critical_weights = _keys(evaluation["critical_weights"], set(_CRITICAL_IDS), "evaluation.critical_weights", required=set(_CRITICAL_IDS))
    for rule_id, weight in critical_weights.items():
        _positive_number(weight, f"evaluation.critical_weights.{rule_id}")
    numeric = _keys(data["numeric"], {"coordinate_step", "distance_uncertainty", "area_uncertainty"}, "numeric", required={"coordinate_step", "distance_uncertainty", "area_uncertainty"})
    for key, value in numeric.items():
        _positive_number(value, f"numeric.{key}")
    if numeric["coordinate_step"] != 0.01:
        raise ContractError("policy numeric.coordinate_step must be 0.01 project units")
    inventory = _keys(data["inventory"], {"auxiliary_room_types", "max_ensuites_per_bedroom", "room_counts"}, "inventory", required={"auxiliary_room_types", "max_ensuites_per_bedroom", "room_counts"})
    if inventory["auxiliary_room_types"] != ["hallway"]:
        raise ContractError("policy auxiliary_room_types currently supports only ['hallway']")
    if type(inventory["max_ensuites_per_bedroom"]) is not int or inventory["max_ensuites_per_bedroom"] < 0:
        raise ContractError("policy max_ensuites_per_bedroom must be a nonnegative integer")
    counts = _keys(inventory["room_counts"], set(ROOMS) | {"hallway"}, "inventory.room_counts", required=set(ROOMS))
    for room_type, bounds in counts.items():
        bounds = _keys(bounds, {"min", "max"}, f"inventory.room_counts.{room_type}", required={"min", "max"})
        if any(type(bounds[key]) is not int or bounds[key] < 0 for key in bounds) or bounds["min"] > bounds["max"]:
            raise ContractError(f"policy inventory.room_counts.{room_type} has invalid range")
    room_sizes = _keys(data["room_sizes"], set(ROOMS) | {"hallway"}, "room_sizes", required=set(ROOMS))
    for room_type, config in room_sizes.items():
        allowed = {"min_clear_width"} if room_type == "hallway" else {"small", "medium", "large", "min_usable_width"}
        if room_type == "garage":
            allowed.add("min_usable_length")
        if room_type == "veranda":
            allowed.update({"min_usable_depth", "min_usable_breadth"})
        config = _keys(config, allowed, f"room_sizes.{room_type}")
        if room_type != "hallway":
            for category in SIZES:
                item = _keys(config.get(category), {"min_area", "max_area"}, f"room_sizes.{room_type}.{category}", required={"min_area", "max_area"})
                for key, value in item.items():
                    _positive_number(value, f"room_sizes.{room_type}.{category}.{key}")
                if item["min_area"] > item["max_area"]:
                    raise ContractError(f"policy room_sizes.{room_type}.{category} minimum exceeds maximum")
        for key, value in config.items():
            if key not in SIZES:
                _positive_number(value, f"room_sizes.{room_type}.{key}")
    _keys(data["rules"], {"inward_recess", "exterior_exposure", "circulation"}, "rules", required={"inward_recess", "exterior_exposure", "circulation"})
    rules = data["rules"]
    _keys(rules["inward_recess"], {"min_width", "max_depth_to_width", "max_nesting"}, "rules.inward_recess", required={"min_width", "max_depth_to_width", "max_nesting"})
    _keys(rules["exterior_exposure"], {"bedroom_min_length", "kitchen_min_length", "bathroom_min_length", "attached_bathroom_min_length", "front_prohibited_types"}, "rules.exterior_exposure", required={"bedroom_min_length", "kitchen_min_length", "bathroom_min_length", "attached_bathroom_min_length", "front_prohibited_types"})
    _keys(rules["circulation"], {"pedestrian_footprint_width", "hallway_clear_width", "private_intermediate_types"}, "rules.circulation", required={"pedestrian_footprint_width", "hallway_clear_width", "private_intermediate_types"})
    for section, values in rules.items():
        for key, value in values.items():
            if isinstance(value, list):
                if not all(isinstance(item, str) for item in value):
                    raise ContractError(f"policy rules.{section}.{key} must contain strings")
            elif section == "inward_recess" and key == "max_nesting":
                if type(value) is not int or value < 0:
                    raise ContractError("policy rules.inward_recess.max_nesting must be a nonnegative integer")
            else:
                _positive_number(value, f"rules.{section}.{key}", zero=True)
    openings = _keys(data["openings"], {"interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access", "window", "spacing", "privacy", "daylight"}, "openings", required={"interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access", "window", "spacing", "privacy", "daylight"})
    for kind in ("interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access"):
        table = _keys(openings[kind], {"min_width", "max_width", "min_end_clearance"}, f"openings.{kind}", required={"min_width", "min_end_clearance"})
        for key, value in table.items():
            _positive_number(value, f"openings.{kind}.{key}", zero=key == "min_end_clearance")
        if table.get("max_width", table["min_width"]) < table["min_width"]:
            raise ContractError(f"policy openings.{kind} maximum width is below its minimum")
    window = _keys(openings["window"], {"min_width", "min_end_clearance", "bathroom", "attached_bathroom"}, "openings.window", required={"min_width", "min_end_clearance"})
    for key in ("min_width", "min_end_clearance"):
        _positive_number(window[key], f"openings.window.{key}", zero=key == "min_end_clearance")
    for room_type in {"bathroom", "attached_bathroom"} & set(window):
        override = _keys(window[room_type], {"min_width", "min_end_clearance"}, f"openings.window.{room_type}")
        for key, value in override.items():
            _positive_number(value, f"openings.window.{room_type}.{key}", zero=key == "min_end_clearance")
    spacing = _keys(openings["spacing"], {"window_spacing_min", "allow_grouped_window_spacing_exception"}, "openings.spacing", required={"window_spacing_min", "allow_grouped_window_spacing_exception"})
    _positive_number(spacing["window_spacing_min"], "openings.spacing.window_spacing_min", zero=True)
    if type(spacing["allow_grouped_window_spacing_exception"]) is not bool:
        raise ContractError("policy openings.spacing.allow_grouped_window_spacing_exception must be boolean")
    _keys(openings["privacy"], {"closable_interface_types"}, "openings.privacy", required={"closable_interface_types"})
    if not isinstance(openings["privacy"]["closable_interface_types"], list) or not all(isinstance(item, str) for item in openings["privacy"]["closable_interface_types"]):
        raise ContractError("policy openings.privacy.closable_interface_types must be a string array")
    _keys(openings["daylight"], {"allow_living_veranda_interface"}, "openings.daylight", required={"allow_living_veranda_interface"})
    if type(openings["daylight"]["allow_living_veranda_interface"]) is not bool:
        raise ContractError("policy openings.daylight.allow_living_veranda_interface must be boolean")
    scoring = _keys(data["scoring"], {"weights", "rules"}, "scoring", required={"weights", "rules"})
    weights = _keys(scoring["weights"], {"room_shape", "room_sizing", "footprint", "utilization", "exposure_placement", "openings", "circulation", "relationships"}, "scoring.weights", required={"room_shape", "room_sizing", "footprint", "utilization", "exposure_placement", "openings", "circulation", "relationships"})
    for key, value in weights.items():
        _positive_number(value, f"scoring.weights.{key}", zero=True)
    if not isinstance(scoring["rules"], dict) or set(scoring["rules"]) != QUALITY_IDS:
        raise ContractError("policy scoring.rules must define exactly the supported quality rule IDs")
    for rule_id, values in scoring["rules"].items():
        values = _keys(values, QUALITY_FIELDS[rule_id], f"scoring.rules.{rule_id}", required=QUALITY_FIELDS[rule_id] - ({"preferred_area_bands"} if rule_id == "SI-01" else set()))
        if type(values["enabled"]) is not bool:
            raise ContractError(f"policy scoring.rules.{rule_id}.enabled must be boolean")
        _positive_number(values["weight"], f"scoring.rules.{rule_id}.weight", zero=True)
        for key, value in values.items():
            if key in {"enabled", "weight"}:
                continue
            if rule_id == "SI-01" and key == "preferred_area_bands":
                bands = _keys(value, {f"{room}_{size}" for room in ROOMS for size in SIZES}, "scoring.rules.SI-01.preferred_area_bands")
                for name, item in bands.items():
                    item = _keys(item, {"min", "max"}, f"scoring.rules.SI-01.preferred_area_bands.{name}", required={"min", "max"})
                    for field in ("min", "max"):
                        _positive_number(item[field], f"scoring.rules.SI-01.preferred_area_bands.{name}.{field}")
                    if item["min"] > item["max"]:
                        raise ContractError(f"policy SI-01 preferred band {name} has min greater than max")
                continue
            if isinstance(value, dict):
                nested_names = set(ROOMS) | {"hallway", "interior_door", "bathroom_door", "main_entrance", "secondary_entrance", "passage", "window", "bathroom_window", "living_room", "veranda", "garage", "communal", "bedrooms", "bathroom_bedroom", "bedroom_kitchen", "dining_kitchen", "bedroom_living", "dining_bedroom", "veranda_living", "ensuite_common", "kitchen_living", "dining_living", "living_to_bedroom", "bedroom_pair", "bedroom_to_kitchen", "non_ensuite_bedroom_to_common_bath", "kitchen_to_dining", "living_to_dining", "veranda_to_living", "veranda_to_kitchen", "living_to_common_bath", "authorized_approach_interface", "other_permitted", "preferred_spread", "zero_spread", "preferred_setback", "zero_setback", "preferred_distance", "zero_distance", "preferred_length", "zero_length", "preferred_unserved_share", "zero_unserved_share"}
                if set(value) - nested_names:
                    raise ContractError(f"policy scoring.rules.{rule_id}.{key} has unsupported identifiers")
                for name, item in value.items():
                    if isinstance(item, dict):
                        if set(item) - {"compared_type", "reference_type", "min_ratio", "max_ratio", "weight", "preferred_distance", "zero_distance", "preferred_setback", "zero_setback", "preferred_length", "zero_length", "preferred_unserved_share", "zero_unserved_share", "preferred_spread", "zero_spread"}:
                            raise ContractError(f"policy scoring.rules.{rule_id}.{key}.{name} has unsupported fields")
                        for item_key, item_value in item.items():
                            if item_key in {"compared_type", "reference_type"}:
                                if not isinstance(item_value, str):
                                    raise ContractError(f"policy scoring.rules.{rule_id}.{key}.{name}.{item_key} must be a string")
                            else:
                                _positive_number(item_value, f"scoring.rules.{rule_id}.{key}.{name}.{item_key}", zero=True)
                    else:
                        _positive_number(item, f"scoring.rules.{rule_id}.{key}.{name}", zero=True)
            elif isinstance(value, list):
                if not all(isinstance(item, str) for item in value):
                    raise ContractError(f"policy scoring.rules.{rule_id}.{key} must contain strings")
            else:
                _positive_number(value, f"scoring.rules.{rule_id}.{key}", zero=True)
    rules = scoring["rules"]
    ordered = {
        "SH-01": ("preferred_aspect", "zero_aspect"),
        "SH-02": ("preferred_depth_width", "zero_depth_width"),
        "SH-03": ("preferred_short_perimeter_share", "zero_short_perimeter_share"),
        "SI-03.bedroom": ("preferred_spread", "zero_spread"),
        "SI-03.bathroom": ("preferred_spread", "zero_spread"),
        "SI-03.attached_bathroom": ("preferred_spread", "zero_spread"),
        "FP-03": ("preferred_excess_turns", "zero_excess_turns"),
        "FP-04": ("preferred_perimeter_ratio", "zero_perimeter_ratio"),
        "FP-05": ("preferred_pocket_share", "zero_pocket_share"),
        "UT-02": ("preferred_hallway_living_ratio", "zero_hallway_living_ratio"),
        "EX-03": ("zero_rear_length", "preferred_rear_length"),
        "PL-02": ("zero_rear_share", "preferred_rear_share"),
        "OP-10": ("preferred_redundant_share", "zero_redundant_share"),
        "OP-11": ("zero_passage_width", "preferred_passage_width"),
        "CI-07": ("preferred_unserved_share", "zero_unserved_share"),
        "RE-01": ("preferred_distance", "zero_distance"),
    }
    for key, (lower, upper) in ordered.items():
        section, _, nested = key.partition(".")
        threshold_data = rules[section][nested] if nested else rules[section]
        if threshold_data[upper] <= threshold_data[lower]:
            raise ContractError(f"policy scoring.rules.{key} thresholds must satisfy {upper} > {lower}")
    if rules["SH-04"]["zero_usable_share"] >= rules["SH-04"]["preferred_usable_share"]:
        raise ContractError("policy scoring.rules.SH-04 must satisfy zero_usable_share < preferred_usable_share")
    if not rules["SI-01"]["lower_zero_factor"] < 1 < rules["SI-01"]["upper_zero_factor"]:
        raise ContractError("policy scoring.rules.SI-01 factors must bracket 1")
    ut = rules["UT-03"]
    if not ut["zero_below_share"] < ut["preferred_min_share"] <= ut["preferred_max_share"] < ut["zero_above_share"]:
        raise ContractError("policy scoring.rules.UT-03 shares must be ordered around its preferred band")
    op09 = rules["OP-09"]
    if abs(op09["clearance_weight"] + op09["remaining_wall_weight"] - 1) > 1e-9 or op09["zero_remaining_wall_share"] >= op09["preferred_remaining_wall_share"]:
        raise ContractError("policy scoring.rules.OP-09 weights must sum to 1 and wall-share thresholds must increase")
    ci06 = rules["CI-06"]
    if abs(ci06["distance_weight"] + ci06["detour_weight"] - 1) > 1e-9 or ci06["zero_detour"] <= ci06["preferred_detour"]:
        raise ContractError("policy scoring.rules.CI-06 weights must sum to 1 and detour thresholds must increase")
    for name, route in ci06["routes"].items():
        if route["zero_length"] <= route["preferred_length"]:
            raise ContractError(f"policy scoring.rules.CI-06.routes.{name} length thresholds must increase")
    op12 = rules["OP-12"]
    if op12["zero_main_setback"] <= op12["preferred_main_setback"]:
        raise ContractError("policy scoring.rules.OP-12 main setback thresholds must increase")
    if not 0 <= op12["service_orientation_weight"] <= 1 or op12["main_weight"] + op12["service_weight"] <= 0:
        raise ContractError("policy scoring.rules.OP-12 service orientation weight must be within [0,1] and entry weights must not both be zero")
    if rules["FP-05"]["preferred_recess_ratio"] >= data["rules"]["inward_recess"]["max_depth_to_width"] or rules["FP-05"]["zero_pocket_share"] <= rules["FP-05"]["preferred_pocket_share"]:
        raise ContractError("policy scoring.rules.FP-05 preference thresholds must be below their zero-score thresholds")
    if rules["SI-02"]["full_penalty_ratio_delta"] <= 0:
        raise ContractError("policy scoring.rules.SI-02 full_penalty_ratio_delta must be positive")
    for name, relation in rules["SI-02"]["relations"].items():
        if "min_ratio" not in relation and "max_ratio" not in relation:
            raise ContractError(f"policy scoring.rules.SI-02.relations.{name} needs a min_ratio or max_ratio")
        if "min_ratio" in relation and "max_ratio" in relation and relation["min_ratio"] > relation["max_ratio"]:
            raise ContractError(f"policy scoring.rules.SI-02.relations.{name} minimum ratio exceeds maximum")
    for name in ("bedroom", "bathroom", "attached_bathroom"):
        spread = rules["SI-03"][name]
        if spread["zero_spread"] <= spread["preferred_spread"]:
            raise ContractError(f"policy scoring.rules.SI-03.{name} zero_spread must exceed preferred_spread")
    if rules["OP-12"]["zero_service_route"] <= rules["OP-12"]["preferred_service_route"]:
        raise ContractError("policy scoring.rules.OP-12 service route thresholds must increase")
    for name in ("living_room", "veranda", "garage"):
        item = rules["PL-01"][name]
        if item["zero_setback"] <= item["preferred_setback"]:
            raise ContractError(f"policy scoring.rules.PL-01.{name} setback thresholds must increase")
    for name in ("communal", "bedrooms"):
        item = rules["RE-02"][name]
        if item["zero_distance"] <= item["preferred_distance"]:
            raise ContractError(f"policy scoring.rules.RE-02.{name} distance thresholds must increase")
    for name in ("veranda_living", "garage_living", "garage_kitchen", "garage_veranda"):
        item = rules["RE-03"][name]
        if item["zero_distance"] <= item["preferred_distance"]:
            raise ContractError(f"policy scoring.rules.RE-03.{name} distance thresholds must increase")
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_policy_toml(text: str) -> Policy:
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise ContractError(f"policy exceeds {MAX_DOCUMENT_BYTES} UTF-8 bytes")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ContractError(f"invalid policy TOML: {exc}") from exc
    fingerprint = _validate(data)
    return Policy(freeze(data), fingerprint, data["profile_id"])


def load_policy_file(path: str | Path) -> Policy:
    try:
        return load_policy_toml(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        raise ContractError(f"cannot read policy file {path}: {exc}") from exc


def validate_requirements(requirements: Requirements, policy: Policy) -> None:
    """Reject trusted room requests that contradict the selected residential profile."""
    if not isinstance(requirements, Requirements):
        raise ContractError("requirements must be a decoded Requirements value")
    if not isinstance(policy, Policy):
        raise ContractError("policy must be a resolved immutable Policy value")
    if not isinstance(requirements.buildable, Polygon2):
        raise ContractError("requirements.buildable must be a Polygon2")
    for index, point in enumerate(requirements.buildable.vertices):
        _number(point.x, f"requirements.buildable[{index}].x")
        _number(point.y, f"requirements.buildable[{index}].y")
    buildable = ShapelyPolygon([(float(point.x), float(point.y)) for point in requirements.buildable.vertices])
    if not buildable.is_valid or buildable.area <= 0:
        raise ContractError("requirements.buildable polygon must be simple and have positive area")
    if requirements.front not in {"north", "south", "east", "west"}:
        raise ContractError("requirements.front must be north, south, east, or west")
    if requirements.size not in SIZES:
        raise ContractError("requirements.size must be small, medium, or large")
    if not requirements.rooms or len(requirements.rooms) > 256:
        raise ContractError("requirements.rooms must be a nonempty bounded tuple")
    if len({room.id for room in requirements.rooms}) != len(requirements.rooms):
        raise ContractError("requirement room IDs must be unique")
    room_types = {room.id: room.type for room in requirements.rooms}
    for room in requirements.rooms:
        _id(room.id, "requirements room id")
        if not isinstance(room.type, RoomType):
            raise ContractError(f"requirements room {room.id!r} has an unsupported room type")
        if room.size not in SIZES:
            raise ContractError(f"requirements room {room.id!r} has an unsupported size category")
        if room.attached_to is not None:
            _id(room.attached_to, f"requirements room {room.id}.attached_to")
            if room.type != RoomType.ATTACHED_BATHROOM or room_types.get(room.attached_to) != RoomType.BEDROOM:
                raise ContractError(f"requirements room {room.id!r} has invalid attached-bathroom ownership")
    if requirements.max_occupied_area is not None and (not requirements.max_occupied_area.is_finite() or requirements.max_occupied_area <= 0):
        raise ContractError("requirements.max_occupied_area must be finite and positive")
    counts = {room_type: sum(room.type.value == room_type for room in requirements.rooms) for room_type in ROOMS}
    bounds = policy.data["inventory"]["room_counts"]
    for room_type, count in counts.items():
        rule = bounds[room_type]
        if not rule["min"] <= count <= rule["max"]:
            raise ContractError(f"trusted requirements request {count} {room_type} rooms; policy allows {rule['min']} through {rule['max']}")
    for room in requirements.rooms:
        if room.type.value not in policy.data["room_sizes"] or room.size not in policy.data["room_sizes"][room.type.value]:
            raise ContractError(f"trusted requirements select unsupported size {room.size!r} for {room.type.value}")
