"""M-A-1 local profile upgrades; never modify shared SQLite configuration."""
from copy import deepcopy


def upgrade_profile(payload, default):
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
