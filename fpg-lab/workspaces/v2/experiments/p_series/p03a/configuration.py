"""P-03-A local profile upgrades; never modify shared SQLite configuration."""
from copy import deepcopy
from pathlib import Path

from fpg_core import default_generation_document

from fpg_lab.foundation.configuration import experiment_settings, merge_settings, read_config

from .sizing import SIZING_VERSION, without_derived_fields

OPENING_GENERATION_VERSION = 4
EVALUATION_VERSION = 5


def default_profile(*, layered=False):
    """Resolve the V2 computational defaults and P-03-A configuration overrides."""
    document = default_generation_document()
    document["ma2"] = document.pop("generation_policy")
    root = Path(__file__).resolve().parent
    name = "configuration.default.toml"
    overrides = experiment_settings(root, name) if layered else read_config(root / name)
    return merge_settings(document, overrides)


def upgrade_opening_policy(local, default):
    """Migrate active opening profiles once, without resetting unrelated preferences."""
    if "opening_generation" not in local:
        local["opening_generation"] = deepcopy(default["opening_generation"])
        local["opening_generation_version"] = OPENING_GENERATION_VERSION
        return
    version = local.get("opening_generation_version", 1)
    if version == OPENING_GENERATION_VERSION:
        return

    if version == 2:
        access = local["opening_generation"]["policy"]["required_access_room_types"]
        access[:] = [room_type for room_type in access if room_type != "garage"]
        version = 3
    if version not in (1, 3):
        return

    openings = local["opening_generation"]
    template = default["opening_generation"]
    interior = openings["interior_doors"]
    if version == 1:
        openings["dimensions"]["door_width"] = 8
        if openings.get("secondary_entrance_policy") is None:
            openings["secondary_entrance_policy"] = deepcopy(template["secondary_entrance_policy"])
        for policy in (interior["default"], *(value for _, value in interior["overrides"]),
                       openings["secondary_entrance_policy"]):
            policy.update(door_width=8, minimum_clearance=1, minimum_shared_wall=10)
            policy["preferred_clearance"] = max(1, policy["preferred_clearance"])
        if openings.get("cased_opening_policy") is None:
            openings["cased_opening_policy"] = deepcopy(template["cased_opening_policy"])
        openings["cased_opening_policy"].update(minimum_clearance=0, minimum_shared_wall=9)
        openings["cased_opening_width_range"] = [
            9, openings.get("cased_opening_width_range", template["cased_opening_width_range"])[1]
        ]
        if openings.get("main_entrance_policy") is None:
            openings["main_entrance_policy"] = deepcopy(template["main_entrance_policy"])
        main = openings["main_entrance_policy"]
        main["minimum_shared_wall"] = max(14, main["minimum_shared_wall"],
                                          main["door_width"] + 2 * main["minimum_clearance"])
        if openings["name"] == "ma1-openings-v1":
            openings["name"] = template["name"]
        access = openings["policy"]["required_access_room_types"]
        access[:] = [room_type for room_type in access if room_type != "garage"]

    _normalize_opening_policy_fields(openings, template)
    local["opening_generation_version"] = OPENING_GENERATION_VERSION


def _normalize_opening_policy_fields(openings, template):
    interior = openings["interior_doors"]
    interior["default"].setdefault("center_remaining_space_threshold", 6)
    thresholds = {"bathroom": 3, "attached_bathroom": 3}
    for room_type, policy in interior["overrides"]:
        policy.setdefault("center_remaining_space_threshold", thresholds.get(room_type, 6))

    cased = openings.get("cased_opening_policy")
    if cased is None:
        cased = openings["cased_opening_policy"] = deepcopy(template["cased_opening_policy"])
    has_legacy_threshold = "cased_opening_center_threshold" in openings
    legacy_threshold = openings.pop("cased_opening_center_threshold", None)
    if "center_remaining_space_threshold" not in cased:
        if not has_legacy_threshold:
            cased["center_remaining_space_threshold"] = 10
        elif legacy_threshold is None:
            cased["center_remaining_space_threshold"] = None
        elif legacy_threshold == 20:
            cased["center_remaining_space_threshold"] = 10
        else:
            # The old threshold measured full wall length. Convert custom values
            # to an approximate remaining-space cutoff using the preferred width.
            cased["center_remaining_space_threshold"] = max(
                0, legacy_threshold - cased["door_width"]
            )
    cased.setdefault(
        "desired_minimum_clearance",
        min(
            max(1, cased["minimum_clearance"]),
            cased["preferred_clearance"],
        ),
    )


def normalize_historical_opening_policy(openings):
    """Decode the retired global field without adding new policy preferences."""
    if "cased_opening_center_threshold" not in openings:
        return
    legacy_threshold = openings.pop("cased_opening_center_threshold")
    policy = openings.get("cased_opening_policy")
    if policy is None or "center_remaining_space_threshold" in policy:
        return
    if legacy_threshold is None:
        policy["center_remaining_space_threshold"] = None
    elif legacy_threshold == 20:
        policy["center_remaining_space_threshold"] = 10
    else:
        # The old value measured full wall length; this is the documented
        # approximate conversion to remaining space after the preferred width.
        policy["center_remaining_space_threshold"] = max(
            0, legacy_threshold - policy["door_width"]
        )


def _upgrade_legacy_profile(payload, default):
    if "ma2" in payload and payload.get("preprocessing") is not None:
        return payload
    # Existing E-02-A-derived local profiles retain unrelated settings.
    result = deepcopy(payload)
    result["ma2"] = deepcopy(default["ma2"])
    result["preprocessing"] = deepcopy(default["preprocessing"])
    for name, stage in result["floor_plan_solver"].items():
        current = default["floor_plan_solver"][name]
        new_hard = {item["key"]: item for item in current["hard_constraints"]}
        changed = {"hallway_dimensions", "hallway_shared_wall", "front_wall_setback",
                   "living_room_front", "minimum_coverage"}
        old_wall = next((item for item in stage["hard_constraints"]
                         if item["key"] == "fully_shared_wall"), None)
        stage["hard_constraints"] = [
            deepcopy(new_hard[item["key"]]) if item["key"] in changed else item
            for item in stage["hard_constraints"] if item["key"] != "fully_shared_wall"
        ]
        for key in changed | {"room_relations", "hallway_connectivity"}:
            if not any(item["key"] == key for item in stage["hard_constraints"]):
                stage["hard_constraints"].append(deepcopy(new_hard[key]))
        wall = old_wall or next(item for item in current["soft_constraints"]
                               if item["key"] == "fully_shared_wall")
        stage["soft_constraints"] = [item for item in stage["soft_constraints"]
                                     if item["key"] != "fully_shared_wall"]
        stage["soft_constraints"].append({**deepcopy(wall), "weight": 1})
        for item in stage["soft_constraints"]:
            if item["key"] == "room_center_line":
                item["weight"] = 0
        if name == "initial":
            stage["seed"] = deepcopy(current["seed"])
    return result


def _upgrade_sizing(payload, default):
    """Migrate active profiles to the count-independent generation policy."""
    result = deepcopy(_upgrade_legacy_profile(payload, default))
    local = result["ma2"]
    if local.get("room_sizing_version") == SIZING_VERSION and "room_sizing" in local:
        return result
    sizing = local.get("room_sizing") or deepcopy(default["ma2"]["room_sizing"])
    old_hall = sizing["special_rooms"]["hallway"]
    hall = deepcopy(default["ma2"]["room_sizing"]["special_rooms"]["hallway"])
    old_minimum = (old_hall["minimum_area"] if "room_sizing" in local
                   else result["preprocessing"].get("hallway_area_buffer", 120))
    if 0 < old_minimum <= hall["maximum_width"] * hall["sizes"]["small"]["maximum_length"]:
        hall["minimum_area"] = old_minimum
    sizing["special_rooms"]["hallway"] = hall
    local["room_sizing"] = sizing
    local["room_sizing_version"] = SIZING_VERSION
    local["minimum_coverage_ratio"] = default["ma2"]["minimum_coverage_ratio"]
    local.pop("coverage_reduction_percentage_points", None)
    local.pop("average_hallway_area", None)
    for key in ("required_area_buffer", "floor_area_buffer"):
        result["preprocessing"][key] = default["preprocessing"][key]
    for stage in result["floor_plan_solver"].values():
        stage.setdefault("hallway_count_range", None)
    return without_derived_fields(result)


def upgrade_profile(payload, default):
    """Upgrade active profiles only; historical run snapshots keep their settings."""
    result = _upgrade_sizing(payload, default)
    result = deepcopy(result)
    initial = result["floor_plan_solver"]["initial"]["hard_constraints"]
    if not any(item["key"] == "room_zoning" for item in initial):
        initial.append(deepcopy(next(item for item in default["floor_plan_solver"]["initial"]["hard_constraints"]
                                     if item["key"] == "room_zoning")))
    for name, stage in result["floor_plan_solver"].items():
        template = next(item for item in default["floor_plan_solver"][name]["hard_constraints"]
                        if item["key"] == "exterior_wall_exposure")
        exposure = next((item for item in stage["hard_constraints"]
                         if item["key"] == "exterior_wall_exposure"), None)
        if exposure is None:
            exposure = {"key": "exterior_wall_exposure", "settings": {"rules": []}}
            stage["hard_constraints"].append(exposure)
        rules = exposure["settings"]["rules"]
        for rule in template["settings"]["rules"]:
            if rule["id"] in (
                "bathroom_exterior", "attached_bathroom_exterior",
                "bedroom_exterior", "kitchen_exterior",
                "bathroom_no_front_exposure",
            ):
                rules[:] = [item for item in rules if item["id"] != rule["id"]]
                rules.append(deepcopy(rule))
        soft_template = next(
            item for item in default["floor_plan_solver"][name]["soft_constraints"]
            if item["key"] == "exterior_wall_exposure"
        )
        soft = next((item for item in stage["soft_constraints"]
                     if item["key"] == "exterior_wall_exposure"), None)
        preference = next(rule for rule in soft_template["settings"]["rules"]
                          if rule["id"] == "kitchen_no_front_exposure")
        if soft is None:
            stage["soft_constraints"].append({
                "key": soft_template["key"],
                "weight": soft_template["weight"],
                "settings": {"rules": [deepcopy(preference)]},
            })
        else:
            # Replace the previous partial-exposure preference in active
            # profiles as well as adding it to older profiles.
            soft_rules = soft["settings"]["rules"]
            soft_rules[:] = [rule for rule in soft_rules if rule["id"] != preference["id"]]
            soft_rules.append(deepcopy(preference))
    if "veranda_side_exposure" not in result["ma2"]:
        result = deepcopy(result)
        result["ma2"]["veranda_side_exposure"] = True
        for stage in result["floor_plan_solver"].values():
            for item in stage["soft_constraints"]:
                if item["key"] == "room_orientation" and item["weight"] == 2:
                    item["weight"] = 4
    # Replace obsolete wall-extension settings once; preserve unrelated profile
    # settings and allow further edits after the profile has adopted the current version.
    current = next((item for item in default["post_processing"]["processors"]
                    if item["processor_id"] == "wall_extension"), None)
    if current is not None:
        processors = (result.get("post_processing") or {}).get("processors", [])
        index = next((i for i, item in enumerate(processors)
                      if item["processor_id"] == "wall_extension"), None)
        if index is None:
            result = deepcopy(result)
            result["post_processing"] = deepcopy(default["post_processing"])
        elif processors[index]["config"].get("transformation_version") != current["config"]["transformation_version"]:
            result = deepcopy(result)
            previous = result["post_processing"]["processors"][index]["config"]
            if previous.get("transformation_version") in ("wall_extension:v6", "wall_extension:v7"):
                # Replace the search policy, preserving tuned geometric limits.
                previous.update(
                    transformation_version=current["config"]["transformation_version"],
                    max_recess_ratio=current["config"]["max_recess_ratio"],
                    required_recess_ratio=current["config"]["required_recess_ratio"],
                    repair_optional_recesses=current["config"]["repair_optional_recesses"],
                )
            else:
                result["post_processing"]["processors"][index]["config"] = deepcopy(current["config"])
    processors = (result.get("post_processing") or {}).get("processors", [])
    if not any(item["processor_id"] == "veranda_expansion" for item in processors):
        template = next(item for item in default["post_processing"]["processors"]
                        if item["processor_id"] == "veranda_expansion")
        index = next((i for i, item in enumerate(processors)
                      if item["processor_id"] == "wall_extension"), len(processors))
        processors.insert(index, deepcopy(template))
    veranda = next(item for item in processors
                   if item["processor_id"] == "veranda_expansion")
    veranda["config"].setdefault("min_expansion_width", 10)
    if not any(item["processor_id"] == "exterior_boundary_regularization" for item in processors):
        template = next(item for item in default["post_processing"]["processors"]
                        if item["processor_id"] == "exterior_boundary_regularization")
        index = next((i + 1 for i, item in enumerate(processors)
                      if item["processor_id"] == "wall_extension"),
                     next((i for i, item in enumerate(processors)
                           if item["processor_id"] == "hallway_merge"), len(processors)))
        processors.insert(index, deepcopy(template))
    ratios = result["preprocessing"]["supported_aspect_ratios"]
    additions = [rule for rule in default["preprocessing"]["supported_aspect_ratios"]
                 if rule["label"] in ("9:16", "16:9")
                 and not any(item["label"] == rule["label"] or
                             abs(item["canonical_value"] - rule["canonical_value"]) <= 1e-6
                             for item in ratios)]
    if additions:
        result = deepcopy(result)
        result["preprocessing"]["supported_aspect_ratios"].extend(deepcopy(additions))
    missing = []
    for name, stage in result["floor_plan_solver"].items():
        if not any(item["key"] == "room_orientation" for item in stage["soft_constraints"]):
            preference = next(
                (item for item in default["floor_plan_solver"][name]["soft_constraints"]
                 if item["key"] == "room_orientation"),
                None,
            )
            if preference is not None:
                missing.append((name, preference))
    if missing:
        result = deepcopy(result)
        for name, preference in missing:
            result["floor_plan_solver"][name]["soft_constraints"].append(deepcopy(preference))
    if result["ma2"].get("evaluation_version") != default["ma2"]["evaluation_version"]:
        version = result["ma2"].get("evaluation_version")
        # Preserve tuned thresholds from active v1/v2 profiles. Adopt the new
        # explicit score allocation and independent critical gate.
        previous = (result.get("floor_plan_scoring") or {}).get("evaluators", [])
        if version == 3 and previous:
            template = next(rule for rule in default["floor_plan_scoring"]["evaluators"]
                            if rule["key"] == "inward_recess")
            previous[:] = [rule for rule in previous if rule["key"] != "inward_recess"]
            previous.append(deepcopy(template))
        elif version in (1, 2) and previous:
            previous_by_key = {rule["key"]: rule for rule in previous}
            upgraded = deepcopy(default["floor_plan_scoring"])
            for rule in upgraded["evaluators"]:
                old = previous_by_key.get(rule["key"])
                if old is None:
                    continue
                settings = deepcopy(old["settings"])
                rule["settings"].update(settings)
                rule["enabled"] = old["enabled"]
                if rule["key"] == "architectural_floor_traffic_quality":
                    traffic = rule["settings"]
                    traffic.update(route_weight=80, interference_weight=0,
                                   complete_bedroom_routes=True, hallway_utilization_weight=20)
                    route_rules = traffic["routes"]["route_rules"]
                    if not any(r["source_type"] == "bedroom" and r["target_type"] == "bedroom"
                               for r in route_rules):
                        template = next(r for r in default["floor_plan_scoring"]["evaluators"]
                                        if r["key"] == rule["key"])
                        pair = next(r for r in template["settings"]["routes"]["route_rules"]
                                    if r["rule_id"] == "bedroom_bedroom")
                        route_rules.append(deepcopy(pair))
                elif rule["key"] == "living_space_quality":
                    rule["settings"].update(living_balance_weight=60, hallway_balance_weight=40,
                                            preferred_hallway_ratio=.5, zero_score_hallway_ratio=1.)
            if version == 1:
                traffic = next(r for r in upgraded["evaluators"] if r["key"] == "architectural_floor_traffic_quality")
                privacy = next(r for r in upgraded["evaluators"] if r["key"] == "private_zone_quality")
                privacy["settings"]["walking_clearance"] = traffic["settings"]["routes"]["walking_clearance"]
            result["floor_plan_scoring"] = upgraded
        elif version == 4 and previous:
            previous_by_key = {rule["key"]: rule for rule in previous}
            upgraded = deepcopy(default["floor_plan_scoring"])
            for rule in upgraded["evaluators"]:
                old = previous_by_key.get(rule["key"])
                if old is not None:
                    rule["settings"] = deepcopy(old["settings"])
                    rule["enabled"] = old["enabled"]
            result["floor_plan_scoring"] = upgraded
        else:
            result["floor_plan_scoring"] = deepcopy(default["floor_plan_scoring"])
        result["ma2"]["evaluation_version"] = default["ma2"]["evaluation_version"]
    upgrade_opening_policy(result["ma2"], default["ma2"])
    # Add the new soft preferences to active profiles only. Explicit null/false
    # disables them, and historical run snapshots keep their original defaults.
    openings = result["ma2"]["opening_generation"]
    template = default["ma2"]["opening_generation"]
    openings.setdefault("secondary_entrance_prefer_rear_end", template["secondary_entrance_prefer_rear_end"])
    # Add new access and connection policies to active profiles only.
    # Explicit false is retained; historical snapshots keep legacy behavior.
    for key in (
        "require_living_hallway_connectivity",
        "prefer_living_dining_cased_opening",
        "prefer_living_hallway_cased_opening_per_wall",
    ):
        openings["policy"].setdefault(key, template["policy"][key])
    policy = openings["policy"]
    if "prefer_dining_hallway_cased_opening_per_wall" not in policy:
        policy["prefer_dining_hallway_cased_opening_per_wall"] = True
        policy["room_door_caps"] = [entry for entry in policy["room_door_caps"]
                                    if entry[0] != "dining_room"]
        wall_caps = policy.setdefault("room_wall_passage_caps", [])
        wall_caps[:] = [entry for entry in wall_caps if entry[0] != "dining_room"]
        wall_caps.append(["dining_room", 1])
        for pair in (("kitchen", "hallway"), ("dining_room", "hallway")):
            for pairs in (policy["allowed_room_pairs"], policy["cased_opening_pairs"]):
                if not any(set(existing) == set(pair) for existing in pairs):
                    pairs.append(list(pair))
    policy.setdefault("prefer_hallway_access", template["policy"]["prefer_hallway_access"])
    return result
