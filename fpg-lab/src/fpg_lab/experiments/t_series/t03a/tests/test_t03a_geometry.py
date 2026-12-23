from copy import deepcopy

import pytest

from fpg_lab.experiments.t_series.t03a.geometry import footprints, random_candidate
from fpg_lab.experiments.t_series.t03a.preparation import prepare, templates
from fpg_lab.experiments.t_series.t03a.spatial import distribution, occupancy, proximity


def test_candidate_geometry_and_reproducible_random_placement():
    spec = prepare(templates()["Full"], 2)
    candidate = []
    for room in spec.rooms:
        row = {"room_id": str(room.id), "x": 0, "y": 0}
        if room.room_type.value == "hallway":
            row.update(orientation="horizontal", length=20)
        elif room.room_type.value in ("garage", "veranda"):
            row["orientation"] = "vertical"
        candidate.append(row)
    before = deepcopy(candidate)
    first = random_candidate(spec, candidate, 41)
    assert first == random_candidate(spec, candidate, 41)
    result, shortfall = footprints(spec, first, "medium")
    assert len(result) == len(spec.rooms)
    assert candidate == before
    assert all(room.shape.area > 0 for room in result)
    assert shortfall == 0
    first.append(first[0])
    with pytest.raises(ValueError, match="Duplicate"):
        footprints(spec, first, "medium")


def test_spatial_scores_are_bounded_for_overlapping_candidate():
    spec = prepare(templates()["Average"], 1)
    candidate = []
    for room in spec.rooms:
        row = {"room_id": str(room.id), "x": 0, "y": 0}
        if room.room_type.value == "hallway":
            row.update(orientation="horizontal", length=20)
        elif room.room_type.value in ("garage", "veranda"):
            row["orientation"] = "vertical"
        candidate.append(row)
    rooms, _ = footprints(spec, candidate, "medium")
    score, details = occupancy(spec, rooms)
    assert score < 100
    assert any(item["overflow"] > 0 for item in details)
    assert 0 <= distribution(rooms)[0] <= 100
    assert 0 <= proximity(rooms)[0] <= 100
