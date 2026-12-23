"""Focused checks for replay indexing and stored hint-map layers."""

import json

from fpg_lab.experiments.t_series.t01a.archive_canvas import hint_payload
from fpg_lab.experiments.t_series.t01a.hint_replay import ObservationIndex


def test_replay_index_incremental_commit_and_seek(tmp_path):
    log = tmp_path / "observations.jsonl"
    log.write_text(
        json.dumps({"evaluation_id": 1, "score": 0}) + "\n"
        + json.dumps({"evaluation_id": 2, "score": 90}) + "\n",
        encoding="utf-8",
    )
    index = ObservationIndex(tmp_path)
    index.sync(1)
    assert len(index.offsets) == 1
    assert index.read(1)["score"] == 0
    assert index.read(2) is None
    index.sync(2)
    assert index.positions == {1: 1, 2: 2}
    assert index.read(2)["score"] == 90
    with log.open("a", encoding="utf-8") as stream:
        stream.write('{"evaluation_id": 3')
    index.sync(3)
    assert len(index.offsets) == 2
    with log.open("a", encoding="utf-8") as stream:
        stream.write(', "score": 72}\n')
    index.sync(3)
    assert index.read(3)["score"] == 72
    assert index.positions[3] == 3


def test_hint_layers_are_independent_and_preserve_geometry():
    grid = {"x_positions": [0, 10, 20], "y_positions": [0, 10, 20]}
    living = {"room_id": "living_1", "hint_index": 0, "room_type": "living_room", "x": 10, "y": 10}
    hallway = {"room_id": "hallway_1", "hint_index": 0, "room_type": "hallway", "x": 10, "y": 20}
    route = {"nodes": [{"x": 10, "y": 10}, {"x": 10, "y": 20}], "traffic_class": "public"}
    record = {
        "evaluation_id": 8,
        "raw": {"grid": grid, "points": [living, hallway]},
        "refined": {"grid": grid, "points": [living]},
        "circulation": {"result": {"final_circulation": {"routes": [route]}}},
    }
    raw = hint_payload(record, raw=True, refined=False)
    assert len(raw["raw"]) == 2
    assert raw["refined"] == []
    both = hint_payload(record, raw=True, refined=True, removed=True, routes=True)
    assert both["bounds"] == [0, 0, 20, 20]
    assert len(both["raw"]) == 1
    assert len(both["refined"]) == 1
    assert len(both["removed"]) == 1
    assert both["routes"] == [{"nodes": route["nodes"], "traffic": "public"}]
    assert len(record["raw"]["points"]) == 2
    assert not hint_payload(None)["available"]
