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
from .domain import Policy, Polygon2, Requirements, RoomType, RouteRequirement, freeze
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
    "FP-03": {"enabled", "weight", "preferred_excess_turns", "zero_excess_turns", "short_step_length", "significant_step"},
    "FP-04": {"enabled", "weight", "preferred_perimeter_ratio", "zero_perimeter_ratio"},
    "FP-05": {"enabled", "weight", "preferred_recess_ratio", "preferred_pocket_share", "zero_pocket_share"},
    "UT-02": {"enabled", "weight", "preferred_hallway_indoor_ratio", "zero_hallway_indoor_ratio", "denominator_room_types"},
    "UT-03": {"enabled", "weight", "preferred_min_share", "preferred_max_share", "zero_below_share", "zero_above_share"},
    "EX-03": {"enabled", "weight", "preferred_rear_length", "zero_rear_length", "eligible_types"},
    "PL-01": {"enabled", "weight", "living_room", "veranda", "garage"},
    "PL-02": {"enabled", "weight", "zero_rear_share", "preferred_rear_share"},
    "EX-04": {"enabled", "weight", "preferred_setback", "room_types"},
    "EX-05": {"enabled", "weight", "preferred_exposure", "room_types"},
    "EX-06": {"enabled", "weight", "eligible_roles"},
    "OP-08": {"enabled", "weight", "hallway_min_exterior_exposure", "preferred_total_window_width"},
    "OP-09": {"enabled", "weight", "clearance_weight", "remaining_wall_weight", "zero_remaining_wall_share", "preferred_remaining_wall_share", "preferred_end_clearance"},
    "OP-10": {"enabled", "weight"},
    "OP-11": {"enabled", "weight", "zero_passage_width", "preferred_passage_width"},
    "OP-12": {"enabled", "weight", "preferred_main_setback", "zero_main_setback", "non_approach_cap"},
    "CI-06": {"enabled", "weight", "distance_weight", "detour_weight", "preferred_detour", "zero_detour", "routes"},
    "CI-07": {"enabled", "weight", "preferred_unserved_share", "zero_unserved_share"},
    "CI-08": {"enabled", "weight", "intermediate_room_penalties"},
    "CI-09": {"enabled", "weight", "zero_distance"},
    "RE-01": {"enabled", "weight"},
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


def _validate_route_requirements(value: Any) -> None:
    fields = {
        "requirement_id", "rule_id", "source_selection", "source_role", "source_room_types",
        "destination_selection", "destination_room_types", "target_cardinality", "applicability",
        "required_reachability", "prohibited_intermediate_types", "permitted_intermediate_types",
        "endpoint_exceptions", "conditional_exemption", "missing_target_behavior", "max_distance",
        "preferred_distance", "preferred_detour", "intermediate_room_penalties", "aggregation",
        "quality_route_key",
    }
    if not isinstance(value, list) or not value:
        raise ContractError("policy rules.circulation.route_requirements must be a nonempty array of tables")
    known_types = set(ROOMS) | {"hallway"}
    ids = set()
    rules = set()
    quality_keys = set()
    service_route_count = 0
    for index, raw in enumerate(value):
        path = f"rules.circulation.route_requirements[{index}]"
        optional = {"source_role", "max_distance", "preferred_distance", "preferred_detour", "quality_route_key"}
        item = _keys(raw, fields, path, required=fields - optional)
        name, rule_id = item["requirement_id"], item["rule_id"]
        if not isinstance(name, str) or not name or name in ids:
            raise ContractError(f"policy {path}.requirement_id must be a unique nonempty string")
        ids.add(name)
        if not isinstance(rule_id, str) or rule_id not in {"CI-01", "CI-02", "CI-03", "CI-04", "CI-09"}:
            raise ContractError(f"policy {path}.rule_id is unsupported")
        rules.add(rule_id)
        service_route_count += rule_id == "CI-09"
        if not isinstance(item["source_selection"], str) or item["source_selection"] not in {"entrance_owner", "room_types"}:
            raise ContractError(f"policy {path}.source_selection is unsupported")
        if not isinstance(item["destination_selection"], str) or item["destination_selection"] not in {"required_rooms", "room_types"}:
            raise ContractError(f"policy {path}.destination_selection is unsupported")
        if item["source_selection"] == "entrance_owner":
            if (not isinstance(item.get("source_role"), str) or item["source_role"] not in {"main_entrance", "secondary_entrance"}
                    or item["source_room_types"]):
                raise ContractError(f"policy {path} entrance owner source requires an entrance source_role and an empty source_room_types list")
        elif item.get("source_role") not in {None, ""} or not item["source_room_types"]:
            raise ContractError(f"policy {path} room source requires source_room_types and no source_role")
        if not item["destination_room_types"]:
            raise ContractError(f"policy {path} destination needs destination_room_types")
        for key in ("source_room_types", "destination_room_types", "prohibited_intermediate_types", "permitted_intermediate_types"):
            room_types = item[key]
            if (not isinstance(room_types, list) or
                    not all(isinstance(room_type, str) and room_type in known_types for room_type in room_types) or
                    len(set(room_types)) != len(room_types)):
                raise ContractError(f"policy {path}.{key} must contain unique supported room types")
        if set(item["prohibited_intermediate_types"]) & set(item["permitted_intermediate_types"]):
            raise ContractError(f"policy {path} cannot both permit and prohibit an intermediate room type")
        if not isinstance(item["target_cardinality"], str) or item["target_cardinality"] not in {"all", "any_per_source"}:
            raise ContractError(f"policy {path}.target_cardinality is unsupported")
        if not isinstance(item["applicability"], str) or item["applicability"] not in {"always", "when_source_present", "when_endpoints_present"}:
            raise ContractError(f"policy {path}.applicability is unsupported")
        if item["required_reachability"] is not True:
            raise ContractError(f"policy {path}.required_reachability must be true for critical route requirements")
        if (not isinstance(item["endpoint_exceptions"], list)
                or not all(isinstance(role, str) for role in item["endpoint_exceptions"])
                or not set(item["endpoint_exceptions"]) <= {"source", "destination"}):
            raise ContractError(f"policy {path}.endpoint_exceptions supports only source and destination")
        if len(set(item["endpoint_exceptions"])) != len(item["endpoint_exceptions"]):
            raise ContractError(f"policy {path}.endpoint_exceptions cannot repeat values")
        if not isinstance(item["conditional_exemption"], str) or item["conditional_exemption"] not in {"none", "owned_navigable_ensuite"}:
            raise ContractError(f"policy {path}.conditional_exemption is unsupported")
        if not isinstance(item["missing_target_behavior"], str) or item["missing_target_behavior"] not in {"fail", "blocked", "not_applicable"}:
            raise ContractError(f"policy {path}.missing_target_behavior is unsupported")
        for key in ("max_distance", "preferred_distance", "preferred_detour"):
            threshold = item.get(key)
            if threshold is not None:
                _positive_number(threshold, f"policy {path}.{key}")
        if item.get("max_distance") is not None and item.get("preferred_distance") is not None and item["preferred_distance"] > item["max_distance"]:
            raise ContractError(f"policy {path}.preferred_distance cannot exceed max_distance")
        if item.get("preferred_detour") is not None and item["preferred_detour"] < 1:
            raise ContractError(f"policy {path}.preferred_detour must be at least 1")
        penalties = item["intermediate_room_penalties"]
        if not isinstance(penalties, dict):
            raise ContractError(f"policy {path}.intermediate_room_penalties must be a table")
        for room_type, penalty in penalties.items():
            if room_type not in known_types:
                raise ContractError(f"policy {path}.intermediate_room_penalties has unsupported room type {room_type!r}")
            _positive_number(penalty, f"policy {path}.intermediate_room_penalties.{room_type}", zero=True)
        if not isinstance(item["aggregation"], str) or item["aggregation"] not in {"mean", "worst_target"}:
            raise ContractError(f"policy {path}.aggregation is unsupported")
        quality_key = item.get("quality_route_key")
        if quality_key is not None:
            if (not isinstance(quality_key, str)
                    or quality_key not in {"kitchen_to_dining", "service_entrance_to_kitchen"}):
                raise ContractError(f"policy {path}.quality_route_key is unsupported")
            expected_rule = "CI-04" if quality_key == "kitchen_to_dining" else "CI-09"
            if rule_id != expected_rule:
                raise ContractError(f"policy {path}.quality_route_key does not match its rule_id")
            if quality_key in quality_keys:
                raise ContractError(f"policy {path}.quality_route_key must be unique")
            quality_keys.add(quality_key)
        if item.get("preferred_distance") is not None and quality_key != "service_entrance_to_kitchen":
            raise ContractError(f"policy {path}.preferred_distance is supported only for the service route")
        if item.get("preferred_detour") is not None and quality_key != "kitchen_to_dining":
            raise ContractError(f"policy {path}.preferred_detour is supported only for kitchen-to-dining quality")
    if not {"CI-01", "CI-02", "CI-03", "CI-04", "CI-09"} <= rules:
        raise ContractError("policy route requirements must cover critical CI-01 through CI-04 and service route CI-09")
    if service_route_count != 1:
        raise ContractError("policy route requirements must define exactly one CI-09 service route")
    if quality_keys != {"kitchen_to_dining", "service_entrance_to_kitchen"}:
        raise ContractError("policy route requirements must identify kitchen-to-dining and service-route quality relationships")


def _parse_route_requirements(value: list[dict]) -> tuple[RouteRequirement, ...]:
    return tuple(RouteRequirement(
        requirement_id=item["requirement_id"], rule_id=item["rule_id"],
        source_selection=item["source_selection"], source_role=item.get("source_role") or None,
        source_room_types=tuple(item["source_room_types"]),
        destination_selection=item["destination_selection"],
        destination_room_types=tuple(item["destination_room_types"]),
        target_cardinality=item["target_cardinality"], applicability=item["applicability"],
        required_reachability=item["required_reachability"],
        prohibited_intermediate_types=tuple(item["prohibited_intermediate_types"]),
        permitted_intermediate_types=tuple(item["permitted_intermediate_types"]),
        endpoint_exceptions=tuple(item["endpoint_exceptions"]),
        conditional_exemption=item["conditional_exemption"],
        missing_target_behavior=item["missing_target_behavior"],
        max_distance=item.get("max_distance"), preferred_distance=item.get("preferred_distance"),
        preferred_detour=item.get("preferred_detour"),
        intermediate_room_penalties=tuple(sorted(item["intermediate_room_penalties"].items())),
        aggregation=item["aggregation"], quality_route_key=item.get("quality_route_key"),
    ) for item in value)


def _validate(data: dict) -> str:
    _keys(data, {"schema_version", "profile_id", "project_units_per_meter", "numeric", "inventory", "room_sizes", "rules", "openings", "scoring", "evaluation"}, "root", required={"schema_version", "profile_id", "project_units_per_meter", "numeric", "inventory", "room_sizes", "rules", "openings", "scoring", "evaluation"})
    if type(data["schema_version"]) is not int or data["schema_version"] != 3:
        raise ContractError("unsupported policy schema_version; migrate the profile to version 3 with consolidated category weights, [rules.room_usability], and explicit main-entrance eligible room types")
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
    room_sizes = _keys(data["room_sizes"], set(ROOMS), "room_sizes", required=set(ROOMS))
    for room_type, config in room_sizes.items():
        dimensions = ({"min_usable_width", "min_usable_length"} if room_type == "garage" else
                      {"min_usable_depth", "min_usable_breadth"} if room_type == "veranda" else
                      {"min_usable_width"})
        allowed = set(SIZES) | dimensions
        config = _keys(config, allowed, f"room_sizes.{room_type}", required=allowed)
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
    _keys(data["rules"], {"inward_recess", "exterior_exposure", "circulation", "room_usability"}, "rules", required={"inward_recess", "exterior_exposure", "circulation", "room_usability"})
    rules = data["rules"]
    _keys(rules["inward_recess"], {"min_width", "max_depth_to_width", "max_nesting", "max_branches"}, "rules.inward_recess", required={"min_width", "max_depth_to_width", "max_nesting", "max_branches"})
    _keys(rules["exterior_exposure"], {"bedroom_min_length", "kitchen_min_length", "bathroom_min_length", "attached_bathroom_min_length", "front_prohibited_types", "minimum_by_room_type"}, "rules.exterior_exposure", required={"bedroom_min_length", "kitchen_min_length", "bathroom_min_length", "attached_bathroom_min_length", "front_prohibited_types"})
    _keys(rules["circulation"], {"pedestrian_footprint_width", "hallway_clear_width", "private_intermediate_types", "route_requirements"}, "rules.circulation", required={"pedestrian_footprint_width", "hallway_clear_width", "private_intermediate_types", "route_requirements"})
    room_type_lists = ((rules["circulation"]["private_intermediate_types"], "rules.circulation.private_intermediate_types"),
                       (rules["exterior_exposure"]["front_prohibited_types"], "rules.exterior_exposure.front_prohibited_types"))
    for values, path in room_type_lists:
        if (not isinstance(values, list) or
                not all(isinstance(item, str) and item in set(ROOMS) | {"hallway"} for item in values) or
                len(set(values)) != len(values)):
            raise ContractError(f"policy {path} must contain unique supported room types")
    _validate_route_requirements(rules["circulation"]["route_requirements"])
    for section, values in rules.items():
        for key, value in values.items():
            if section == "exterior_exposure" and key == "minimum_by_room_type":
                _keys(value, set(ROOMS) | {"hallway"}, "rules.exterior_exposure.minimum_by_room_type")
                for room_type, minimum in value.items():
                    _positive_number(minimum, f"rules.exterior_exposure.minimum_by_room_type.{room_type}", zero=True)
                continue
            if section == "circulation" and key == "route_requirements":
                continue
            if isinstance(value, list):
                if not all(isinstance(item, str) for item in value):
                    raise ContractError(f"policy rules.{section}.{key} must contain strings")
            elif section == "inward_recess" and key in {"max_nesting", "max_branches"}:
                if type(value) is not int or value < (1 if key == "max_branches" else 0):
                    raise ContractError("policy rules.inward_recess branch limit must be positive and nesting limit nonnegative")
            else:
                _positive_number(value, f"rules.{section}.{key}", zero=True)
    room_usability = _keys(rules["room_usability"], {"room_types", "minimum_usable_area_coverage", "maximum_residual_depth_width"}, "rules.room_usability", required={"room_types", "minimum_usable_area_coverage", "maximum_residual_depth_width"})
    valid_room_types = set(ROOMS) - {"garage", "veranda"}
    room_types = room_usability["room_types"]
    if (not isinstance(room_types, list) or not room_types or
            not all(isinstance(item, str) and item in valid_room_types for item in room_types) or
            len(set(room_types)) != len(room_types)):
        raise ContractError("policy rules.room_usability.room_types must be a nonempty unique list of supported room types (excluding garage, veranda, and hallway)")
    coverage = room_usability["minimum_usable_area_coverage"]
    if isinstance(coverage, bool) or not isinstance(coverage, (int, float)) or not math.isfinite(coverage) or not 0 < coverage <= 1:
        raise ContractError("policy rules.room_usability.minimum_usable_area_coverage must be in (0, 1]")
    _positive_number(room_usability["maximum_residual_depth_width"], "rules.room_usability.maximum_residual_depth_width")
    openings = _keys(data["openings"], {"interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access", "window", "spacing", "privacy", "daylight"}, "openings", required={"interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access", "window", "spacing", "privacy", "daylight"})
    for kind in ("interior_door", "main_entrance", "secondary_entrance", "passage", "vehicle_access"):
        allowed = {"min_width", "max_width", "min_end_clearance"}
        if kind == "main_entrance":
            allowed.add("eligible_room_types")
        table = _keys(openings[kind], allowed, f"openings.{kind}", required={"min_width", "min_end_clearance"} | ({"eligible_room_types"} if kind == "main_entrance" else set()))
        for key, value in table.items():
            if key == "eligible_room_types":
                if (not isinstance(value, list) or not value or
                        not all(isinstance(item, str) and item in ROOMS for item in value) or
                        len(set(value)) != len(value)):
                    raise ContractError("policy openings.main_entrance.eligible_room_types must contain unique supported room types")
            else:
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
    if (not isinstance(openings["privacy"]["closable_interface_types"], list) or
            not all(isinstance(item, str) and item in ROOMS for item in openings["privacy"]["closable_interface_types"]) or
            len(set(openings["privacy"]["closable_interface_types"])) != len(openings["privacy"]["closable_interface_types"])):
        raise ContractError("policy openings.privacy.closable_interface_types must contain unique supported room types")
    _keys(openings["daylight"], {"allow_living_veranda_interface"}, "openings.daylight", required={"allow_living_veranda_interface"})
    if type(openings["daylight"]["allow_living_veranda_interface"]) is not bool:
        raise ContractError("policy openings.daylight.allow_living_veranda_interface must be boolean")
    scoring = _keys(data["scoring"], {"weights", "rules"}, "scoring", required={"weights", "rules"})
    categories = {"DM", "FP", "EX", "OP", "CI", "RE"}
    weights = _keys(scoring["weights"], categories, "scoring.weights", required=categories)
    for key, value in weights.items():
        _positive_number(value, f"scoring.weights.{key}", zero=True)
    if not isinstance(scoring["rules"], dict) or set(scoring["rules"]) != QUALITY_IDS:
        raise ContractError("policy scoring.rules must define exactly the supported quality rule IDs")
    for rule_id, values in scoring["rules"].items():
        values = _keys(values, QUALITY_FIELDS[rule_id], f"scoring.rules.{rule_id}", required=QUALITY_FIELDS[rule_id] - ({"preferred_area_bands"} if rule_id == "SI-01" else set()))
        if type(values["enabled"]) is not bool:
            raise ContractError(f"policy scoring.rules.{rule_id}.enabled must be boolean")
        if rule_id == "OP-10" and values["enabled"]:
            raise ContractError("policy scoring.rules.OP-10 cannot be enabled: redundant-opening scoring is retired")
        if rule_id == "RE-01" and values["enabled"]:
            raise ContractError("policy scoring.rules.RE-01 cannot be enabled: kitchen-dining access is scored by CI route requirements")
        _positive_number(values["weight"], f"scoring.rules.{rule_id}.weight", zero=True)
        if rule_id == "SH-03" and values["weight"] != 0:
            raise ContractError("policy scoring.rules.SH-03 is diagnostic and must have zero weight")
        for key, value in values.items():
            if key in {"enabled", "weight"}:
                continue
            if rule_id == "EX-06" and key == "eligible_roles":
                supported_roles = {"main_entrance", "secondary_entrance"}
                if (not isinstance(value, list) or not value or
                        not all(isinstance(item, str) and item in supported_roles for item in value) or
                        len(set(value)) != len(value)):
                    raise ContractError("policy scoring.rules.EX-06.eligible_roles must contain unique supported entrance roles")
                continue
            if rule_id == "UT-02" and key == "denominator_room_types":
                if (not isinstance(value, list) or not value or
                        not all(isinstance(item, str) and item in ROOMS + ("hallway",) for item in value) or
                        len(set(value)) != len(value)):
                    raise ContractError("policy scoring.rules.UT-02.denominator_room_types must be a nonempty unique list of supported room types")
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
                if key in {"room_types", "eligible_types"} and (
                        not all(item in set(ROOMS) | {"hallway"} for item in value) or len(set(value)) != len(value)):
                    raise ContractError(f"policy scoring.rules.{rule_id}.{key} must contain unique supported room types")
            else:
                _positive_number(value, f"scoring.rules.{rule_id}.{key}", zero=True)
    rules = scoring["rules"]
    route_names = {"living_to_bedroom", "bedroom_pair", "bedroom_to_kitchen",
                   "non_ensuite_bedroom_to_common_bath", "kitchen_to_dining", "living_to_dining",
                   "veranda_to_living", "veranda_to_kitchen", "living_to_common_bath"}
    routes = _keys(rules["CI-06"]["routes"], route_names, "scoring.rules.CI-06.routes", required=route_names)
    for name, route in routes.items():
        fields = {"preferred_length", "zero_length", "weight"}
        _keys(route, fields, f"scoring.rules.CI-06.routes.{name}", required=fields)
    clearances = {"interior_door", "bathroom_door", "main_entrance", "secondary_entrance", "passage", "window", "bathroom_window"}
    _keys(rules["OP-09"]["preferred_end_clearance"], clearances, "scoring.rules.OP-09.preferred_end_clearance", required=clearances)
    penalties = set(ROOMS) | {"hallway", "other_permitted", "authorized_approach_interface"}
    _keys(rules["CI-08"]["intermediate_room_penalties"], penalties, "scoring.rules.CI-08.intermediate_room_penalties", required={"other_permitted", "authorized_approach_interface"})
    for rule_id, names, fields in (
        ("SI-03", ("bedroom", "bathroom", "attached_bathroom"), {"preferred_spread", "zero_spread"}),
        ("PL-01", ("living_room", "veranda", "garage"), {"preferred_setback", "zero_setback"}),
        ("RE-02", ("communal", "bedrooms"), {"preferred_distance", "zero_distance"}),
        ("RE-03", ("veranda_living", "garage_living", "garage_kitchen", "garage_veranda"), {"preferred_distance", "zero_distance"}),
    ):
        for name in names:
            _keys(rules[rule_id][name], fields, f"scoring.rules.{rule_id}.{name}", required=fields)
    _keys(rules["OP-08"]["preferred_total_window_width"], set(ROOMS) | {"hallway"}, "scoring.rules.OP-08.preferred_total_window_width")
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
        "UT-02": ("preferred_hallway_indoor_ratio", "zero_hallway_indoor_ratio"),
        "EX-03": ("zero_rear_length", "preferred_rear_length"),
        "PL-02": ("zero_rear_share", "preferred_rear_share"),
        "OP-11": ("zero_passage_width", "preferred_passage_width"),
        "CI-07": ("preferred_unserved_share", "zero_unserved_share"),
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
    ci09 = rules["CI-09"]
    service_routes = [item for item in data["rules"]["circulation"]["route_requirements"]
                      if item["rule_id"] == "CI-09"]
    if not service_routes or service_routes[0].get("preferred_distance") is None:
        raise ContractError("policy CI-09 service route needs a preferred_distance threshold")
    if ci09["zero_distance"] <= service_routes[0]["preferred_distance"]:
        raise ContractError("policy CI-09 zero_distance must exceed route requirement preferred_distance")
    if rules["FP-05"]["preferred_recess_ratio"] >= data["rules"]["inward_recess"]["max_depth_to_width"] or rules["FP-05"]["zero_pocket_share"] <= rules["FP-05"]["preferred_pocket_share"]:
        raise ContractError("policy scoring.rules.FP-05 preference thresholds must be below their zero-score thresholds")
    if rules["SI-02"]["full_penalty_ratio_delta"] <= 0:
        raise ContractError("policy scoring.rules.SI-02 full_penalty_ratio_delta must be positive")
    for name, relation in rules["SI-02"]["relations"].items():
        _keys(relation, {"compared_type", "reference_type", "min_ratio", "max_ratio", "weight"},
              f"scoring.rules.SI-02.relations.{name}", required={"compared_type", "reference_type"})
        if any(relation[key] not in ROOMS for key in ("compared_type", "reference_type")):
            raise ContractError(f"policy scoring.rules.SI-02.relations.{name} must use supported room types")
        if "min_ratio" not in relation and "max_ratio" not in relation:
            raise ContractError(f"policy scoring.rules.SI-02.relations.{name} needs a min_ratio or max_ratio")
        if "min_ratio" in relation and "max_ratio" in relation and relation["min_ratio"] > relation["max_ratio"]:
            raise ContractError(f"policy scoring.rules.SI-02.relations.{name} minimum ratio exceeds maximum")
    for name in ("bedroom", "bathroom", "attached_bathroom"):
        spread = rules["SI-03"][name]
        if spread["zero_spread"] <= spread["preferred_spread"]:
            raise ContractError(f"policy scoring.rules.SI-03.{name} zero_spread must exceed preferred_spread")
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
    return Policy(freeze(data), fingerprint, data["profile_id"], _parse_route_requirements(data["rules"]["circulation"]["route_requirements"]))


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
    for role, room_id in requirements.required_openings:
        if room_id not in room_types:
            raise ContractError(f"required opening references unknown room {room_id!r}")
    owner_counts = {}
    for room in requirements.rooms:
        if room.attached_to is not None:
            owner_counts[room.attached_to] = owner_counts.get(room.attached_to, 0) + 1
    if any(count > policy.data["inventory"]["max_ensuites_per_bedroom"] for count in owner_counts.values()):
        raise ContractError("requested ensuite ownership exceeds policy limit")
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
