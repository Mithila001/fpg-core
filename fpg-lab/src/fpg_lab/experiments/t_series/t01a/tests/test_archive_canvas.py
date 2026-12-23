"""Focused checks for the flattened archive projection."""

from itertools import product

import pytest

from fpg_lab.experiments.t_series.t01a.archive_canvas import canvas_payload, flat_index


@pytest.mark.parametrize("dimensions", [(3, 3, 4), (2, 3, 4, 2, 3), (3, 3, 4, 3, 3, 3, 3), (1, 1, 1)])
def test_flat_index_preserves_every_address(dimensions):
    cells = product(*(range(size) for size in dimensions))
    indices = [flat_index(cell, dimensions) for cell in cells]
    assert indices == list(range(len(indices)))


def test_canvas_payload_preserves_occupied_cells_and_actual_descriptors():
    data = {
        "dimensions": [3, 3, 4],
        "relative_applicable": True,
        "elites": [
            {"cell": [0, 2, 1], "measures": [-0.8, 0.9, 1], "score": 0, "evaluation_id": 7},
            {"cell": [2, 1, 3], "measures": [0.8, 0.0, 3], "score": 95, "evaluation_id": 9},
        ],
    }
    payload = canvas_payload(data, selected=(2, 1, 3))
    assert payload["capacity"] == 36
    assert payload["columns"] * payload["rows"] >= 36
    assert len(payload["elites"]) == 2
    assert payload["elites"][0]["score"] == 0
    assert payload["elites"][0]["values"] == [-0.8, 0.9, 1]
    assert payload["elites"][1]["index"] == flat_index((2, 1, 3), (3, 3, 4))
    assert payload["selected"] == [2, 1, 3]
    assert payload["axes"][2]["max"] == 3


def test_canvas_payload_before_preprocessing_and_without_relative_groups():
    assert canvas_payload({})["capacity"] == 0
    payload = canvas_payload({"dimensions": [1, 1, 4], "relative_applicable": False})
    assert payload["capacity"] == 4
    assert payload["elites"] == []
    assert [axis["kind"] for axis in payload["axes"]] == ["na", "na", "count"]


def test_invalid_archive_address():
    with pytest.raises(ValueError):
        flat_index((0, 3, 0), (3, 3, 4))
    with pytest.raises(ValueError):
        flat_index((0, 1), (3, 3, 4))


def test_seven_axis_payload_and_inapplicable_hallway_spread():
    from test_encoding import prepared
    from fpg_lab.experiments.t_series.t01a.config import Settings

    axes = Settings().axes(prepared())
    dimensions = [a["bins"] for a in axes]
    payload = canvas_payload({
        "dimensions": dimensions, "axes": axes,
        "elites": [
            {"cell": [0, 2, 1, 0, 0, 1, 0],
             "measures": [-0.7, 0.9, 1, 0, 0, 0.4, 0],
             "score": 90, "evaluation_id": 1},
            {"cell": [0, 2, 2, 0, 0, 1, 1],
             "measures": [-0.7, 0.9, 2, 0, 0, 0.4, 0.5],
             "score": 91, "evaluation_id": 2},
        ],
    })
    assert len(payload["axes"]) == 7
    assert payload["axes"][0]["range"] == (-0.5, 0.5)
    assert payload["axes"][3]["kind"] == "na"
    assert payload["elites"][0]["values"] == [-0.7, 0.9, 1, 0, 0, 0.4, None]
    assert payload["elites"][1]["values"][-1] == 0.5
