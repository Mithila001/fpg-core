import json
from pathlib import Path
from types import SimpleNamespace
from threading import Event

from fpg_lab.experiments.m_series.ma2 import pipeline

ROOT = Path(__file__).resolve().parents[1]

def test_headless_failure_reports_attempt_and_progress(monkeypatch):
    config = json.loads((ROOT / "configuration.default.json").read_text())
    request = json.loads((ROOT / "requirements.default.json").read_text())
    result = SimpleNamespace(status="infeasible", solved=False, message="no solution")
    execution = SimpleNamespace(result=result, details=None, metadata=None)
    monkeypatch.setattr(pipeline, "generate_floor_plan", lambda *a, **k: execution)
    monkeypatch.setattr(pipeline, "result_document", lambda x: {"details": None})
    events = []
    output = pipeline.generate(request, config, random_seed=42, progress=lambda **event: events.append(event))
    assert output["status"] == "unsuccessful"
    assert output["attempts"][0]["seed"] == 42
    assert output["floor_plan"] is None
    assert events

def test_hints_reach_initial_solver(monkeypatch):
    config = json.loads((ROOT / "configuration.default.json").read_text())
    request = json.loads((ROOT / "requirements.default.json").read_text())
    snapshot = pipeline.prepare_generation(request, config, random_seed=42)
    spec = pipeline.SPEC.validate_python(snapshot["input"]["specification"])
    room_id = str(spec.rooms[0].id)
    received = []
    def solve(solve_request, **kwargs):
        received.append(solve_request)
        return SimpleNamespace(result=SimpleNamespace(status="infeasible", solved=False, message="no solution"), details=None)
    monkeypatch.setattr(pipeline, "generate_floor_plan", solve)
    monkeypatch.setattr(pipeline, "result_document", lambda x: {"details": None})
    output = pipeline.generate(request, config, random_seed=42, hint_points={room_id: (1, 1)})
    assert output["status"] == "unsuccessful"
    assert received[0].candidate_hints[0].room_id == room_id
    assert received[0].config.seed.source == pipeline.SeedSource.CANDIDATE_HINTS
    assert received[0].config.seed.position_tolerance is None

def test_cancel_before_preparation():
    event = Event()
    event.set()
    result = pipeline.generate({}, {}, cancel_event=event)
    assert result["status"] == "cancelled"
    assert result["floor_plan"] is None


def test_prepared_hints_are_validated_and_do_not_mutate_snapshot(monkeypatch):
    config = json.loads((ROOT / "configuration.default.json").read_text())
    request = json.loads((ROOT / "requirements.default.json").read_text())
    snapshot = pipeline.prepare_generation(request, config, random_seed=42)
    spec = pipeline.SPEC.validate_python(snapshot["input"]["specification"])
    room_id = str(spec.rooms[0].id)
    received = []

    def solve(solve_request, **kwargs):
        received.append(solve_request)
        return SimpleNamespace(result=SimpleNamespace(status="infeasible", solved=False, message="no solution"), details=None)

    monkeypatch.setattr(pipeline, "generate_floor_plan", solve)
    monkeypatch.setattr(pipeline, "result_document", lambda x: {"details": None})
    pipeline.execute_generation(snapshot, hint_points={room_id: (1, 1)})
    assert received[0].candidate_hints[0].room_id == room_id
    assert snapshot["hint_points"] is None
    invalid = pipeline.execute_generation(snapshot, hint_points={room_id: (-1, 1)})
    assert invalid["status"] == "failed"
    assert len(received) == 1
