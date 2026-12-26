import pytest
from experiments.p_series.p03a.configuration import default_profile
from experiments.p_series.p03a.runtime import Runtime
from experiments.p_series.p03a.storage import Store

from fpg_lab.foundation.configuration import read_config


def test_local_profiles_and_setup_survive_reopen(tmp_path):
    store = Store(tmp_path)
    default = store.profile("research-default")
    store.save_profile("custom", default)
    store.set_setup("ma1_profile", "custom")
    reopened = Store(tmp_path)
    assert reopened.profile("custom") == default
    assert reopened.setup() == {"ma1_profile": "custom"}
    with pytest.raises(ValueError, match="already exists"):
        reopened.save_profile("custom", default)


def test_run_snapshot_is_independent(tmp_path):
    store = Store(tmp_path)
    document = {"request": {"rooms": []}, "selected_hallway_count": 2}
    run_id = store.create_run(document)
    document["selected_hallway_count"] = 3
    assert store.read_run(run_id)["snapshot"]["selected_hallway_count"] == 2


def test_cancel_and_recover(tmp_path):
    store = Store(tmp_path)
    run_id = store.create_run({"maps": {}})
    store.request_stop(run_id)
    with pytest.raises(InterruptedError):
        store.update_run(run_id, check_stop=True, status="running")
    store.recover()
    assert store.read_run(run_id)["status"] == "interrupted"
    assert store.create_run({"maps": {}}) > run_id


def test_local_default_profile_and_lock(tmp_path):
    with RuntimeContext(tmp_path) as runtime:
        validated = runtime.validate_profile(runtime.store.profile("research-default"))
        assert validated.config.floor_plan_solver is not None
        assert not hasattr(runtime, "database")
        with pytest.raises(RuntimeError, match="another process"):
            Runtime(tmp_path)
    with RuntimeContext(tmp_path) as runtime:
        assert runtime.store.profile("research-default")


class RuntimeContext:
    def __init__(self, root):
        self.runtime = Runtime(root)

    def __enter__(self):
        return self.runtime

    def __exit__(self, *_):
        self.runtime.close()


def test_requirements_presets_seed_and_lifecycle(tmp_path):
    from collections import Counter

    store = Store(tmp_path)
    presets = store.presets()
    assert list(presets) == ["Full", "Average"]
    full = Counter(room["room_type"] for room in presets["Full"]["rooms"])
    average = Counter(room["room_type"] for room in presets["Average"]["rooms"])
    assert full == {
        "bedroom": 3, "bathroom": 1, "attached_bathroom": 1,
        "living_room": 1, "kitchen": 1, "dining_room": 1, "garage": 1, "veranda": 1,
    }
    assert average == {
        "bedroom": 2, "bathroom": 1, "living_room": 1, "kitchen": 1,
        "dining_room": 1, "garage": 1, "veranda": 1,
    }
    changed = store.presets()["Full"]
    changed["floor_limits"]["max_width"] = 200
    store.save_preset("Full", changed, presets["Full"])
    store.save_preset("Custom", presets["Average"])
    reopened = Store(tmp_path)
    assert reopened.presets()["Full"]["floor_limits"]["max_width"] == 200
    assert reopened.presets()["Custom"] == reopened.presets()["Average"]
    with pytest.raises(ValueError, match="already exists"):
        reopened.save_preset("Custom", presets["Average"])
    with pytest.raises(ValueError, match="changed"):
        reopened.save_preset("Full", changed, presets["Full"])
    with pytest.raises(ValueError, match="changed"):
        reopened.delete_preset("Full", presets["Full"])
    reopened.delete_preset("Average", reopened.presets()["Average"])
    assert "Average" not in Store(tmp_path).presets()
    reopened.delete_preset("Custom", reopened.presets()["Custom"])
    with pytest.raises(ValueError, match="at least one"):
        reopened.delete_preset("Full", reopened.presets()["Full"])


def test_existing_state_gets_presets_without_overwriting_setup(tmp_path):
    from experiments.p_series.p03a.storage import write_json

    original = {"profiles": Store(tmp_path).profiles(),
                "setup": {"ma1_request": {"old": True}, "ma1_hallway_count": 3}}
    write_json(tmp_path / "state.json", original)
    store = Store(tmp_path)
    assert list(store.presets()) == ["Full", "Average"]
    assert store.setup() == original["setup"]
    store.set_setup("ma1_hallway_count", 4)
    assert Store(tmp_path).setup()["ma1_request"] == {"old": True}


def test_migrate_old_preset_and_profile_without_losing_state(tmp_path):
    from experiments.p_series.p03a.sizing import compile_profile
    from experiments.p_series.p03a.storage import ROOT, read_json, write_json

    profile = compile_profile(default_profile())
    profile["ma2"].pop("room_sizing")
    profile["ma2"].pop("minimum_coverage_ratio")
    profile["ma2"]["coverage_reduction_percentage_points"] = 20
    profile["ma2"]["average_hallway_area"] = 420
    profile["preprocessing"].pop("required_area_buffer")
    profile["preprocessing"]["hallway_area_buffer"] = 120.5
    preset = read_config(ROOT / "requirements.average.toml")
    preset.pop("size")
    for room in preset["rooms"]:
        room["requested_size"] = "large"
    original = {"profiles": {"old": profile}, "presets": {"Old": preset},
                "setup": {"ma1_hallway_count": 3, "ma2_preset_draft": {
                    "name": "Old", "request": preset, "expected": preset}}}
    write_json(tmp_path / "state.json", original)
    store = Store(tmp_path)
    assert store.presets()["Old"]["size"] == "large"
    assert all("requested_size" not in room for room in store.presets()["Old"]["rooms"])
    assert store.setup()["ma2_preset_draft"]["expected"] == store.presets()["Old"]
    assert store.setup()["ma1_hallway_count"] == 3
    assert store.profile("old")["ma2"]["room_sizing"]["special_rooms"]["hallway"]["maximum_width"] == 12
    assert store.profile("old")["ma2"]["minimum_coverage_ratio"] == .8
    assert read_json(tmp_path / "state.pre-room-sizing.json") == original
    with RuntimeContext(tmp_path) as runtime:
        migrated = runtime.validate_profile(runtime.store.profile("old"))
        assert migrated.payload["ma2"]["room_sizing"]["special_rooms"]["hallway"]["minimum_area"] == 120.5


def test_existing_wall_extension_profile_adopts_new_defaults(tmp_path):
    from experiments.p_series.p03a.storage import write_json

    default = Store(tmp_path).profile("research-default")
    old = Store(tmp_path).profile("research-default")
    old_wall = next(item["config"] for item in old["post_processing"]["processors"]
                    if item["processor_id"] == "wall_extension")
    old_wall["transformation_version"] = "wall_extension:v5"
    old_wall.pop("micro_repair_max_depth", None)
    old_wall.pop("micro_repair_max_relative_area", None)
    old_wall["rules"][3]["max_distance"] = 2
    write_json(tmp_path / "state.json", {"profiles": {"custom": old}, "setup": {}})
    updated = Store(tmp_path).profile("custom")
    assert updated["post_processing"] == default["post_processing"]
    new_wall = next(item["config"] for item in updated["post_processing"]["processors"]
                    if item["processor_id"] == "wall_extension")
    assert new_wall["max_candidate_evaluations"] == 4000
    assert new_wall["max_round_candidate_evaluations"] == 1000
    assert new_wall["micro_repair_max_depth"] == 2
    assert new_wall["micro_repair_max_relative_area"] == 0.10
    assert new_wall["hallway_max_widening_width"] == 40
    assert new_wall["hallway_max_widening_depth"] == 10
    assert next(r for r in new_wall["rules"] if r["room_type"] == "hallway")["max_distance"] == 50


def test_v8_upgrade_preserves_custom_wall_extension_limits(tmp_path):
    from experiments.p_series.p03a.storage import write_json

    old = Store(tmp_path).profile("research-default")
    wall = next(item["config"] for item in old["post_processing"]["processors"]
                if item["processor_id"] == "wall_extension")
    wall["transformation_version"] = "wall_extension:v6"
    wall["micro_repair_max_depth"] = 3
    write_json(tmp_path / "state.json", {"profiles": {"custom": old}, "setup": {}})
    updated = Store(tmp_path).profile("custom")
    current = next(item["config"] for item in updated["post_processing"]["processors"]
                   if item["processor_id"] == "wall_extension")
    assert current["transformation_version"] == "wall_extension:v8"
    assert current["required_recess_ratio"] == .75
    assert current["repair_optional_recesses"] is False
    assert current["micro_repair_max_depth"] == 3


def test_opening_policy_upgrade_preserves_old_snapshots(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.storage import write_json

    default = default_profile()
    old = deepcopy(default)
    old["ma2"].pop("opening_generation_version")
    openings = old["ma2"]["opening_generation"]
    for policy in (
        openings["interior_doors"]["default"],
        *(policy for _, policy in openings["interior_doors"]["overrides"]),
        openings["cased_opening_policy"],
    ):
        policy.pop("center_remaining_space_threshold", None)
    openings["cased_opening_policy"].pop("desired_minimum_clearance", None)
    openings["name"] = "custom-openings"
    openings["dimensions"]["door_width"] = 10
    openings["interior_doors"]["default"].update(door_width=10, minimum_shared_wall=12)
    openings["secondary_entrance_policy"].update(door_width=10, minimum_shared_wall=12)
    openings["cased_opening_policy"].update(minimum_clearance=1, minimum_shared_wall=12)
    openings["cased_opening_width_range"][0] = 10
    openings["solver"]["max_time_seconds"] = 23
    original = deepcopy(old)
    write_json(tmp_path / "state.json", {"profiles": {"old": old}, "setup": {}})
    with RuntimeContext(tmp_path) as runtime:
        upgraded = runtime.store.profile("old")
        assert upgraded["ma2"]["opening_generation_version"] == 4
        config = upgraded["ma2"]["opening_generation"]
        assert config["name"] == "custom-openings"
        assert config["solver"]["max_time_seconds"] == 23
        assert config["dimensions"]["door_width"] == 8
        assert config["interior_doors"]["default"]["minimum_shared_wall"] == 10
        assert config["secondary_entrance_policy"]["door_width"] == 8
        assert config["cased_opening_width_range"] == [9, 25]
        assert config["cased_opening_policy"]["minimum_clearance"] == 0
        assert upgrade_profile(upgraded, default) == upgraded
        previous = runtime.validate_profile(old)
        current = runtime.validate_profile(upgraded)
        assert old == original
        assert previous.config.openings.interior_doors.default.door_width == 10
        assert previous.payload["ma2"].get("opening_generation_version", 1) == 1
        for name in ("initial", "refinement_a", "refinement_b"):
            old_use = next(u for u in getattr(previous.config.floor_plan_solver, name).hard_constraints
                           if u.key == "circulation_relationships")
            new_use = next(u for u in getattr(current.config.floor_plan_solver, name).hard_constraints
                           if u.key == "circulation_relationships")
            assert "veranda_living_minimum_overlap" not in old_use.settings
            assert new_use.settings["veranda_living_minimum_overlap"] == 14
            assert new_use.settings["minimum_overlap"] == old_use.settings["minimum_overlap"]



def test_garage_access_upgrade_preserves_other_settings():
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile

    default = default_profile()
    old = deepcopy(default)
    old["ma2"]["opening_generation_version"] = 2
    access = old["ma2"]["opening_generation"]["policy"]["required_access_room_types"]
    access.append("garage")
    upgraded = upgrade_profile(old, default)
    assert upgraded["ma2"]["opening_generation_version"] == 4
    assert upgraded["ma2"]["opening_generation"]["policy"]["required_access_room_types"] == access[:-1]
    assert "garage" in access
    assert upgrade_profile(upgraded, default) == upgraded


def test_opening_placement_preferences_upgrade_existing_profile(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.storage import write_json

    default = default_profile()
    old = deepcopy(default)
    old["ma2"]["opening_generation_version"] = 3
    openings = old["ma2"]["opening_generation"]
    openings["cased_opening_center_threshold"] = 20
    openings["interior_doors"]["default"].pop("center_remaining_space_threshold", None)
    for _, policy in openings["interior_doors"]["overrides"]:
        policy.pop("center_remaining_space_threshold", None)
    openings["cased_opening_policy"].pop("center_remaining_space_threshold", None)
    openings["cased_opening_policy"].pop("desired_minimum_clearance", None)
    old["ma2"]["opening_generation"].pop("secondary_entrance_prefer_rear_end")
    old["ma2"]["opening_generation"]["solver"]["max_time_seconds"] = 23
    write_json(tmp_path / "state.json", {"profiles": {"old": old}, "setup": {}})
    with RuntimeContext(tmp_path) as runtime:
        upgraded = runtime.store.profile("old")
        current = runtime.validate_profile(upgraded).config.openings
        historical = runtime.validate_profile(old).config.openings
        assert current.cased_opening_policy.center_remaining_space_threshold == 10
        assert current.cased_opening_policy.desired_minimum_clearance == 1
        assert current.secondary_entrance_prefer_rear_end
        assert current.solver.max_time_seconds == 23
        assert historical.cased_opening_policy.center_remaining_space_threshold == 10
        assert historical.cased_opening_policy.desired_minimum_clearance is None
        assert historical.interior_doors.default.center_remaining_space_threshold is None
        assert not historical.secondary_entrance_prefer_rear_end

        settings = upgraded["ma2"]["opening_generation"]
        assert "cased_opening_center_threshold" not in settings
        settings["secondary_entrance_prefer_rear_end"] = False
        assert upgrade_profile(upgraded, default) == upgraded


def test_missing_vs_disabled_v3_centering_threshold():
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.pipeline import validate_profile

    default = default_profile()
    source = deepcopy(default)
    source["ma2"]["opening_generation_version"] = 3
    openings = source["ma2"]["opening_generation"]
    for policy in (
        openings["interior_doors"]["default"],
        *(policy for _, policy in openings["interior_doors"]["overrides"]),
        openings["cased_opening_policy"],
    ):
        policy.pop("center_remaining_space_threshold", None)
    openings["cased_opening_policy"].pop("desired_minimum_clearance", None)

    missing = deepcopy(source)
    active_missing = upgrade_profile(missing, default)["ma2"]["opening_generation"]
    assert active_missing["cased_opening_policy"]["center_remaining_space_threshold"] == 10

    disabled = deepcopy(source)
    disabled["ma2"]["opening_generation"]["cased_opening_center_threshold"] = None
    active_disabled = upgrade_profile(disabled, default)["ma2"]["opening_generation"]
    assert active_disabled["cased_opening_policy"]["center_remaining_space_threshold"] is None
    assert active_disabled["cased_opening_policy"]["desired_minimum_clearance"] == 1

    historical = validate_profile(source).config.openings
    assert historical.cased_opening_policy.center_remaining_space_threshold is None
    assert historical.cased_opening_policy.desired_minimum_clearance is None
    assert historical.interior_doors.default.center_remaining_space_threshold is None


def test_v3_custom_center_threshold_uses_documented_conversion():
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile

    default = default_profile()
    old = deepcopy(default)
    openings = old["ma2"]["opening_generation"]
    old["ma2"]["opening_generation_version"] = 3
    openings["cased_opening_center_threshold"] = 24
    openings["cased_opening_policy"].pop("center_remaining_space_threshold")
    openings["cased_opening_policy"].pop("desired_minimum_clearance")
    openings["cased_opening_policy"]["placement_preference"] = "center"
    upgraded = upgrade_profile(old, default)
    result = upgraded["ma2"]["opening_generation"]
    assert result["cased_opening_policy"]["center_remaining_space_threshold"] == 9
    assert result["cased_opening_policy"]["desired_minimum_clearance"] == 1
    assert result["cased_opening_policy"]["placement_preference"] == "center"
    assert "cased_opening_center_threshold" not in result
    assert upgrade_profile(upgraded, default) == upgraded



def test_living_hallway_connectivity_upgrade_is_local(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.storage import write_json

    default = default_profile()
    historical = deepcopy(default)
    key = "require_living_hallway_connectivity"
    historical["ma2"]["opening_generation"]["policy"].pop(key)
    write_json(tmp_path / "state.json", {"profiles": {"old": historical}, "setup": {}})
    with RuntimeContext(tmp_path) as runtime:
        upgraded = runtime.store.profile("old")
        assert runtime.validate_profile(upgraded).config.openings.policy.require_living_hallway_connectivity
        assert not runtime.validate_profile(historical).config.openings.policy.require_living_hallway_connectivity
        upgraded["ma2"]["opening_generation"]["policy"][key] = False
        assert upgrade_profile(upgraded, default) == upgraded



def test_living_dining_preference_upgrade_is_local(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.storage import write_json

    default = default_profile()
    historical = deepcopy(default)
    key = "prefer_living_dining_cased_opening"
    historical["ma2"]["opening_generation"]["policy"].pop(key)
    write_json(tmp_path / "state.json", {"profiles": {"old": historical}, "setup": {}})
    with RuntimeContext(tmp_path) as runtime:
        upgraded = runtime.store.profile("old")
        assert runtime.validate_profile(upgraded).config.openings.policy.prefer_living_dining_cased_opening
        assert not runtime.validate_profile(historical).config.openings.policy.prefer_living_dining_cased_opening
        upgraded["ma2"]["opening_generation"]["policy"][key] = False
        assert upgrade_profile(upgraded, default) == upgraded



def test_living_hallway_per_wall_preference_upgrade(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.storage import write_json

    default = default_profile()
    historical = deepcopy(default)
    key = "prefer_living_hallway_cased_opening_per_wall"
    historical["ma2"]["opening_generation"]["policy"].pop(key)
    write_json(tmp_path / "state.json", {"profiles": {"old": historical}, "setup": {}})
    with RuntimeContext(tmp_path) as runtime:
        upgraded = runtime.store.profile("old")
        assert runtime.validate_profile(upgraded).config.openings.policy.prefer_living_hallway_cased_opening_per_wall
        assert not runtime.validate_profile(historical).config.openings.policy.prefer_living_hallway_cased_opening_per_wall
        upgraded["ma2"]["opening_generation"]["policy"][key] = False
        assert upgrade_profile(upgraded, default) == upgraded


def test_veranda_expansion_upgrade_and_codec():
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import default_profile, upgrade_profile
    from fpg_core.floor_plan_post_processing import decode_post_processing_profile

    default = default_profile()
    old = deepcopy(default)
    processors = old["post_processing"]["processors"]
    veranda = next(item for item in processors if item["processor_id"] == "veranda_expansion")
    veranda["config"].pop("min_expansion_width", None)
    processors[:] = [item for item in processors if item["processor_id"] not in
                     ("veranda_expansion", "exterior_boundary_regularization")]
    upgraded = upgrade_profile(old, default)
    ids = [item["processor_id"] for item in upgraded["post_processing"]["processors"]]
    assert ids.index("veranda_expansion") + 1 == ids.index("wall_extension")
    assert ids.index("wall_extension") + 1 == ids.index("exterior_boundary_regularization")
    assert ids.index("exterior_boundary_regularization") + 1 == ids.index("hallway_merge")
    decoded = decode_post_processing_profile(upgraded["post_processing"])
    use = next(item for item in decoded.processors
               if item.processor_id == "veranda_expansion")
    assert use.config.enabled
    assert use.config.min_expansion_width == 10
    regularization = next(item for item in decoded.processors
                          if item.processor_id == "exterior_boundary_regularization")
    assert regularization.config.general_max_expansion == 5

    configured = deepcopy(default)
    next(item for item in configured["post_processing"]["processors"]
         if item["processor_id"] == "veranda_expansion")["config"]["min_expansion_width"] = 14
    preserved = upgrade_profile(configured, default)
    use = next(item for item in preserved["post_processing"]["processors"]
               if item["processor_id"] == "veranda_expansion")
    assert use["config"]["min_expansion_width"] == 14


def test_opening_access_policy_upgrade_preserves_historical_profile(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile

    default = Store(tmp_path).profile("research-default")
    old = deepcopy(default)
    policy = old["ma2"]["opening_generation"]["policy"]
    policy.pop("prefer_hallway_access", None)
    policy.pop("prefer_dining_hallway_cased_opening_per_wall", None)
    policy["room_door_caps"].append(["dining_room", 2])
    policy["cased_opening_pairs"] = [pair for pair in policy["cased_opening_pairs"]
                                     if set(pair) not in ({"kitchen", "hallway"}, {"dining_room", "hallway"})]
    upgraded = upgrade_profile(old, default)
    assert upgrade_profile(upgraded, default) == upgraded
    with RuntimeContext(tmp_path) as runtime:
        current = runtime.validate_profile(upgraded).config.openings.policy
        historical = runtime.validate_profile(old).config.openings.policy
    assert current.prefer_hallway_access and current.prefer_dining_hallway_cased_opening_per_wall
    assert not historical.prefer_hallway_access and not historical.prefer_dining_hallway_cased_opening_per_wall
    assert all(any(set(pair) == {room, "hallway"} for pair in current.cased_opening_pairs)
               for room in ("kitchen", "dining_room"))
    assert all(kind.value != "dining_room" for kind, _ in current.room_door_caps)


def test_zoning_profile_upgrade_and_round_trip(tmp_path):
    from copy import deepcopy

    from experiments.p_series.p03a.configuration import upgrade_profile
    from experiments.p_series.p03a.runtime import Runtime

    default = default_profile()
    old = deepcopy(default)
    initial = old["floor_plan_solver"]["initial"]["hard_constraints"]
    initial[:] = [item for item in initial if item["key"] != "room_zoning"]
    upgraded = upgrade_profile(old, default)
    zoning = next(item for item in upgraded["floor_plan_solver"]["initial"]["hard_constraints"]
                  if item["key"] == "room_zoning")
    zoning["settings"]["enabled"] = False
    zoning["settings"]["rules"][0]["prohibited"] = [3]
    runtime = Runtime(tmp_path)
    try:
        runtime.save_profile("custom", upgraded)
        loaded = runtime.store.profile("custom")
        saved = next(item for item in loaded["floor_plan_solver"]["initial"]["hard_constraints"]
                     if item["key"] == "room_zoning")
        assert saved["settings"] == zoning["settings"]
        assert all(item["key"] != "room_zoning" for stage in ("refinement_a", "refinement_b")
                   for item in loaded["floor_plan_solver"][stage]["hard_constraints"])
    finally:
        runtime.close()

