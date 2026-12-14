"""M-A-1 local profile upgrades; never modify shared SQLite configuration."""
from copy import deepcopy

from .sizing import SIZING_VERSION, without_derived_fields


def _upgrade_legacy_profile(payload, default):
    if "ma1" in payload and payload.get("preprocessing") is not None:
        return payload
    # Existing E-02-A-derived local profiles retain unrelated settings.
    result = deepcopy(payload)
    result["ma1"] = deepcopy(default["ma1"])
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
    local = result["ma1"]
    if local.get("room_sizing_version") == SIZING_VERSION and "room_sizing" in local:
        return result
    sizing = local.get("room_sizing") or deepcopy(default["ma1"]["room_sizing"])
    old_hall = sizing["special_rooms"]["hallway"]
    hall = deepcopy(default["ma1"]["room_sizing"]["special_rooms"]["hallway"])
    old_minimum = (old_hall["minimum_area"] if "room_sizing" in local
                   else result["preprocessing"].get("hallway_area_buffer", 120))
    if 0 < old_minimum <= hall["maximum_width"] * hall["sizes"]["small"]["maximum_length"]:
        hall["minimum_area"] = old_minimum
    sizing["special_rooms"]["hallway"] = hall
    local["room_sizing"] = sizing
    local["room_sizing_version"] = SIZING_VERSION
    local["minimum_coverage_ratio"] = default["ma1"]["minimum_coverage_ratio"]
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
            if rule["id"] in ("bathroom_exterior", "attached_bathroom_exterior"):
                rules[:] = [item for item in rules if item["id"] != rule["id"]]
                rules.append(deepcopy(rule))
    if "veranda_side_exposure" not in result["ma1"]:
        result = deepcopy(result)
        result["ma1"]["veranda_side_exposure"] = True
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
            if (previous.get("transformation_version") == "wall_extension:v6"
                    and current["config"]["transformation_version"] == "wall_extension:v7"):
                # v7 removes solver inheritance; numerical repair settings are unchanged.
                previous["transformation_version"] = "wall_extension:v7"
            else:
                result["post_processing"]["processors"][index]["config"] = deepcopy(current["config"])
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
    if "opening_generation" not in result["ma1"]:
        result["ma1"]["opening_generation"] = deepcopy(default["ma1"]["opening_generation"])
    return result
