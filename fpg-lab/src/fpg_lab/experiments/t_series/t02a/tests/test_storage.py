import json

import pytest

from fpg_lab.experiments.t_series.t02a import storage
from fpg_lab.foundation.run_storage import observation_path


def _manifest(observation_ids, save_results=True):
    return {"version": storage.VERSION, "save_results": save_results, "observation_ids": observation_ids,
            "created_at": "2026-12-09", "passing_candidates": []}


@pytest.mark.parametrize("save_results", [True, False])
def test_random_access_round_trip(tmp_path, monkeypatch, save_results):
    monkeypatch.setattr(storage, "ROOT", tmp_path / "results")
    path = storage.create(save_results=save_results)
    records = [{"evaluation_id": i, "genome": [0, 1, 2],
                "scores": {"passed": True, "score": 75.123456789,
                           "routes": [{"source": "bedroom_1", "target": "veranda_1",
                                       "points": [[10, 20], [30, 40]]}] * 20}}
               for i in range(12)]
    observation_ids = []
    for record in records:
        observation_ids.append(storage.append(path, record))
    manifest = _manifest(observation_ids, save_results)
    storage.snapshot(path, manifest)
    assert storage.read(path) == manifest
    assert dict(storage.runs())[path]["created_at"] == manifest["created_at"]
    for i in (11, 0, 7, 2, 11):
        assert storage.observation(path, observation_ids[i]) == records[i]
    assert observation_ids == sorted(set(observation_ids))
    assert path.exists() == save_results
    if save_results:
        raw_size = sum(len(json.dumps(record).encode()) for record in records)
        assert sum(p.stat().st_size for p in (path / "observations").rglob("*.zlib")) < raw_size
    else:
        assert not storage.ROOT.exists()
    # A new run discards only temporary data, not saved runs.
    storage.create()
    if save_results:
        assert storage.observation(path, observation_ids[0]) == records[0]
    else:
        with pytest.raises(FileNotFoundError):
            storage.read(path)
        with pytest.raises(FileNotFoundError):
            storage.observation(path, observation_ids[0])
        assert path not in dict(storage.runs())


def test_temporary_limit_preserves_committed_observations(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ROOT", tmp_path / "results")
    path = storage.create(save_results=False)
    record = {"evaluation_id": 1}
    observation_id = storage.append(path, record)
    storage.snapshot(path, _manifest([observation_id], False))
    monkeypatch.setattr(storage, "MAX_TEMPORARY_BYTES", 1)
    with pytest.raises(MemoryError, match="Temporary result limit"):
        storage.append(path, {"evaluation_id": 2})
    assert storage.observation(path, observation_id) == record
    assert storage.read(path)["observation_ids"] == [observation_id]
    assert not path.exists()


def test_incomplete_and_old_records_are_rejected(tmp_path):
    path = storage.create(tmp_path)
    observation_id = storage.append(path, {"evaluation_id": 1})
    target = observation_path(path, observation_id)
    target.write_bytes(target.read_bytes()[:-1])
    with pytest.raises(ValueError, match="Invalid compressed JSON"):
        storage.observation(path, observation_id)
    storage.snapshot(path, {"version": 1})
    with pytest.raises(ValueError, match="Unsupported T02A result format"):
        storage.read(path)
