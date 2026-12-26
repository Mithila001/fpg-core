from experiments.p_series.p03a.configuration import default_profile
from copy import deepcopy

from fpg_lab.foundation.configuration import read_config
from experiments.p_series.plan_view import flexibility_label, flexibility_level, format_area
from experiments.p_series.p03a.configuration import upgrade_profile
from experiments.p_series.p03a.storage import ROOT, read_json


def test_flexibility_labels_distinguish_unavailable_from_low():
    assert flexibility_level(None) == "No data"
    assert flexibility_label({"eligible": False, "reason": "room type disabled"}) == "Disabled"
    assert flexibility_label({"eligible": False, "score": 0, "area_headroom": 0}) == "At limit"
    assert flexibility_label({"eligible": False, "reason": "missing specification"}) == "No data"
    assert flexibility_label({"eligible": True, "score": 0.06}) == "Low · 6/100"
    assert flexibility_label({"eligible": True, "score": 0.39}) == "Moderate · 39/100"
    assert flexibility_label({"eligible": True, "score": 0.8}) == "High · 80/100"
    assert format_area(1110) == "11.10 m²"


def test_add_missing_preference_without_overwriting_custom_weights():
    default = default_profile()
    profile = deepcopy(default)
    for stage in profile["floor_plan_solver"].values():
        stage["soft_constraints"] = [
            use for use in stage["soft_constraints"] if use["key"] != "room_orientation"
        ]
    # Explicitly disabled preferences must survive the active-profile upgrade.
    profile["floor_plan_solver"]["initial"]["soft_constraints"].append({
        "key": "room_orientation", "weight": 0,
        "settings": {"room_types": ["veranda"], "preferred_axis": "y"},
    })
    before = deepcopy(profile)
    upgraded = upgrade_profile(profile, default)
    assert profile == before
    for name, stage in upgraded["floor_plan_solver"].items():
        uses = [use for use in stage["soft_constraints"] if use["key"] == "room_orientation"]
        assert len(uses) == 1
        assert uses[0]["weight"] == (0 if name == "initial" else 4)
        assert uses[0]["settings"]["preferred_axis"] == ("y" if name == "initial" else "x")
        assert stage["hard_constraints"] == before["floor_plan_solver"][name]["hard_constraints"]
    assert upgrade_profile(upgraded, default) == upgraded
