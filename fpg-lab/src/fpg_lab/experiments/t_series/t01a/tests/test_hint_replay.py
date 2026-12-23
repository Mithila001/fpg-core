"""Focused checks for replay indexing and stored hint-map layers."""

from fpg_lab.experiments.t_series.t01a import storage

from fpg_lab.experiments.t_series.t01a.archive_canvas import hint_payload
from fpg_lab.experiments.t_series.t01a.hint_replay import ObservationIndex


def test_replay_index_incremental_commit_and_seek(tmp_path):
    storage.append(tmp_path, {"evaluation_id": 1, "score": 0})
    storage.append(tmp_path, {"evaluation_id": 2, "score": 90})
    index = ObservationIndex(tmp_path)
    index.sync(1)
    assert index.read(1)["score"] == 0
    assert index.read(2) is None
    index.sync(3)
    assert index.count == 2
    assert index.read(2)["score"] == 90
    storage.append(tmp_path, {"evaluation_id": 3, "score": 72})
    index.sync(3)
    assert index.read(3)["score"] == 72
    assert index.contains(3)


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
