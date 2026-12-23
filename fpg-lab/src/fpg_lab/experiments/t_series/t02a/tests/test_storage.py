import json

import pytest

from fpg_lab.experiments.t_series.t02a import storage


def _manifest(offsets, save_results=True):
    return {"version": storage.VERSION, "save_results": save_results, "offsets": offsets,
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
    offsets = []
    for record in records:
        offsets.append(storage.append(path, record))
    manifest = _manifest(offsets, save_results)
    storage.snapshot(path, manifest)
    assert storage.read(path) == manifest
    assert dict(storage.runs())[path] == manifest
    for i in (11, 0, 7, 2, 11):
        assert storage.observation(path, offsets[i]) == records[i]
    assert offsets == sorted(set(offsets))
    assert path.exists() == save_results
    if save_results:
        raw_size = sum(len(json.dumps(record).encode()) for record in records)
        assert (path / storage.OBSERVATIONS).stat().st_size < raw_size
    else:
        assert not storage.ROOT.exists()
    # A new run discards only temporary data, not saved runs.
    storage.create()
    if save_results:
        assert storage.observation(path, offsets[0]) == records[0]
    else:
        with pytest.raises(FileNotFoundError):
            storage.read(path)
        with pytest.raises(FileNotFoundError):
            storage.observation(path, offsets[0])
        assert path not in dict(storage.runs())


def test_temporary_limit_preserves_committed_observations(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ROOT", tmp_path / "results")
    path = storage.create(save_results=False)
    record = {"evaluation_id": 1}
    offset = storage.append(path, record)
    storage.snapshot(path, _manifest([offset], False))
    monkeypatch.setattr(storage, "MAX_TEMPORARY_BYTES", 1)
    with pytest.raises(MemoryError, match="Temporary result limit"):
        storage.append(path, {"evaluation_id": 2})
    assert storage.observation(path, offset) == record
    assert storage.read(path)["offsets"] == [offset]
    assert not path.exists()


def test_incomplete_and_old_records_are_rejected(tmp_path):
    path = storage.create(tmp_path)
    offset = storage.append(path, {"evaluation_id": 1})
    target = path / storage.OBSERVATIONS
    target.write_bytes(target.read_bytes()[:-1])
    with pytest.raises(ValueError, match="Incomplete observation"):
        storage.observation(path, offset)
    storage.snapshot(path, {"version": 1})
    with pytest.raises(ValueError, match="Unsupported T02A result format"):
        storage.read(path)
