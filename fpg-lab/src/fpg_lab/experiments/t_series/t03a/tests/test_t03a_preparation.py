from copy import deepcopy

import pytest

from fpg_lab.foundation.serialization import to_jsonable
from fpg_lab.experiments.t_series.t03a import preparation
from fpg_lab.experiments.t_series.t03a.geometry import initial_candidate
from fpg_lab.experiments.t_series.t03a.preparation import prepare, templates
from fpg_lab.experiments.t_series.t03a.settings import read_settings


def test_generation_uses_evaluated_specification_and_only_center_hints(monkeypatch):
    settings = read_settings()
    prepared = prepare(templates()["Average"], 2, settings)
    points = initial_candidate(prepared, settings)
    saved = {"specification": to_jsonable(prepared.specification),
             "specification_id": prepared.identity, "size": prepared.size, "points": points}

    def execute(snapshot, *, hint_points, collect_diagnostics):
        assert snapshot["input"]["specification"] == saved["specification"]
        assert snapshot["hallway_selection"] == {"mode": "fixed"}
        assert hint_points == {p["room_id"]: [p["x"], p["y"]] for p in points}
        return {"status": "completed"}

    monkeypatch.setattr(preparation, "execute_generation", execute)
    assert preparation.generate_evaluated(saved, settings)["status"] == "completed"
    settings["hallway_count"]["max"] = 4
    with pytest.raises(ValueError, match="Configuration changed"):
        preparation.generate_evaluated(saved, settings)


@pytest.mark.parametrize(("name", "width", "length", "count"), [
    ("Full", 100, 148, 12), ("Average", 98, 131, 10), ("m house", 99, 169, 14),
])
def test_copied_preset_matches_ma1_preprocessing(name, width, length, count):
    prepared = prepare(templates()[name], 2)
    assert (prepared.floor.width, prepared.floor.length, len(prepared.rooms)) == (width, length, count)


def test_invalid_settings_and_candidate_hall_count():
    settings = read_settings()
    settings["weights"]["zone"][0] = -1
    with pytest.raises(ValueError):
        prepare(templates()["Full"], 2, settings)
    with pytest.raises(ValueError):
        prepare(templates()["Full"], 4)


def test_attached_bath_assignment_uses_prepared_order():
    request = deepcopy(templates()["m house"])
    spec = prepare(request, 2)
    relationships = [r for r in spec.room_relations if str(r.source_room_id).startswith("attached_bathroom")]
    assert [list(r.target_room_ids) for r in relationships] == [["bedroom_1"], ["bedroom_2"]]


@pytest.mark.parametrize("size", ["small", "medium", "large"])
def test_all_house_sizes_prepare(size):
    request = deepcopy(templates()["Full"])
    request["size"] = size
    prepared = prepare(request, 3)
    assert prepared.size == size
    assert len([room for room in prepared.rooms if room.room_type.value == "hallway"]) == 3


@pytest.mark.parametrize(("size", "minimum_widths"), [
    ("small", {"bedroom": 25, "living_room": 25, "dining_room": 25, "kitchen": 18,
                "bathroom": 15, "attached_bathroom": 15, "garage": 24, "veranda": 15}),
    ("medium", {"bedroom": 28, "living_room": 32, "dining_room": 28, "kitchen": 22,
                 "bathroom": 16, "attached_bathroom": 16, "garage": 28, "veranda": 18}),
    ("large", {"bedroom": 34, "living_room": 40, "dining_room": 34, "kitchen": 26,
                "bathroom": 20, "attached_bathroom": 18, "garage": 32, "veranda": 22}),
])
def test_room_minimum_widths_follow_trial_size(size, minimum_widths):
    request = deepcopy(templates()["Full"])
    request["size"] = size
    prepared = prepare(request, 2)
    for room in prepared.rooms:
        if room.room_type.value in minimum_widths:
            assert room.size.min_width == minimum_widths[room.room_type.value]
