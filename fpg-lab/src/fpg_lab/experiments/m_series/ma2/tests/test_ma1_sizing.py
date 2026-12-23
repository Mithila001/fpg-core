"""Local sizing configuration, category translation and legacy migration."""
from copy import deepcopy

import pytest

from fpg_lab.foundation.configuration import read_config
from fpg_lab.experiments.m_series.ma2 import flow
from fpg_lab.experiments.m_series.ma2.presets import core_request, upgrade_preset, validate_preset
from fpg_lab.experiments.m_series.ma2.sizing import SPECIAL_DIMENSIONS, SIZING_VERSION, compile_profile, compile_sizing
from fpg_lab.experiments.m_series.ma2.storage import ROOT, read_json


def test_default_sizing_compiles_without_mutating_source():
    profile = read_config(ROOT / "configuration.default.toml")
    before = deepcopy(profile)
    compiled = compile_profile(profile)
    rows = {(row["room_type"], row["size"]): row for row in compiled["preprocessing"]["room_sizes"]}
    assert len(rows) == 24
    assert profile == before
    assert "room_sizes" not in profile["preprocessing"]
    assert rows["bedroom", "small"]["min_area"] == 850
    assert rows["bedroom", "medium"]["min_area"] == 1100
    assert rows["bedroom", "large"]["max_area"] == 2000
    assert rows["bathroom", "small"]["min_area"] == 225
    assert rows["garage", "small"]["min_area"] == 1152
    assert compiled["preprocessing"]["hallway_area_buffer"] == 120
    for stage in compiled["floor_plan_solver"].values():
        settings = {c["key"]: c["settings"] for c in stage["hard_constraints"]}
        assert settings["aspect_ratio"]["overrides"]["bedroom"] == {"min_ratio": .6, "max_ratio": 1.8}
        assert settings["aspect_ratio"][SPECIAL_DIMENSIONS] == {
            "garage_minimum_length": 48, "veranda_ratio": {"min_ratio": 1.2, "max_ratio": 3.5},
            "side_exposure": True,
        }
        assert settings["hallway_dimensions"]["minimum_width"] == 10
        assert settings["hallway_dimensions"]["maximum_width"] == 12


def test_invalid_sizing():
    sizing = read_config(ROOT / "configuration.default.toml")["ma2"]["room_sizing"]
    sizing["regular_rooms"]["bedroom"]["sizes"]["medium"]["min_area"] = 1000
    with pytest.raises(ValueError, match="overlap"):
        compile_sizing(sizing)


def test_explicit_variant_limits_survive_profile_compilation():
    profile = read_config(ROOT / "configuration.default.toml")
    variants = profile["ma2"]["room_sizing"]["regular_rooms"]["bedroom"]["sizes"]
    variants["medium"] = {"min_width": 28, "max_width": 37, "min_area": 1120, "max_area": 1490}
    rows = compile_profile(profile)["preprocessing"]["room_sizes"]
    assert [row for row in rows if row["room_type"] == "bedroom"] == [
        {"room_type": "bedroom", "size": size, **limits} for size, limits in variants.items()
    ]


def test_preset_category_is_explicit():
    preset = read_config(ROOT / "requirements.average.toml")
    for size in ("small", "medium", "large"):
        normalized = validate_preset({**preset, "size": size})
        assert normalized["size"] == size
        assert all("requested_size" not in room for room in normalized["rooms"])
        translated = core_request(normalized)
        assert "size" not in translated
        assert all(room["requested_size"] == size for room in translated["rooms"])
    with pytest.raises(ValueError, match="house size"):
        validate_preset({**preset, "size": "unknown"})
    bad = deepcopy(preset)
    bad["rooms"][0]["requested_size"] = "small"
    with pytest.raises(ValueError, match="per-room"):
        validate_preset(bad)
    del bad["size"]
    assert upgrade_preset(bad)["size"] == "small"


@pytest.mark.parametrize("size,area", [("small", 850), ("medium", 1100), ("large", 1500)])
def test_actual_preprocessing_uses_preset_size(tmp_path, size, area):
    from fpg_lab.experiments.m_series.ma2.runtime import Runtime

    runtime = Runtime(tmp_path)
    try:
        profile = runtime.store.profile("research-default")
        validated = runtime.validate_profile(profile)
        assert "room_sizing" in validated.payload["ma2"]
        assert "room_sizes" not in validated.payload["preprocessing"]
        assert validated.payload["ma2"]["room_sizing_version"] == SIZING_VERSION
        assert runtime.validate_profile(validated.payload).payload == validated.payload
        preset = read_config(ROOT / "requirements.average.toml")
        snapshot = flow.prepare(runtime, {**preset, "size": size}, random_seed=7)
        assert snapshot["input"]["request"]["size"] == size
        assert all("requested_size" not in room for room in snapshot["input"]["request"]["rooms"])
        bedrooms = [room for room in snapshot["input"]["specification"]["rooms"]
                    if room["room_type"] == "bedroom"]
        assert bedrooms and all(room["size"]["min_area"] == area for room in bedrooms)
        veranda = next(room for room in snapshot["input"]["specification"]["rooms"]
                        if room["room_type"] == "veranda")
        assert veranda["size"]["width_axis"] == "any"
    finally:
        runtime.close()


def test_phase_two_snapshot_keeps_legacy_directional_aspect():
    profile = read_config(ROOT / "configuration.default.toml")
    profile["ma2"].pop("room_sizing_version")
    compiled = compile_profile(profile)
    aspect = next(item["settings"] for item in compiled["floor_plan_solver"]["initial"]["hard_constraints"]
                  if item["key"] == "aspect_ratio")
    assert SPECIAL_DIMENSIONS not in aspect
    assert aspect["overrides"]["veranda"] == {"min_ratio": 1.2, "max_ratio": 3.5}
