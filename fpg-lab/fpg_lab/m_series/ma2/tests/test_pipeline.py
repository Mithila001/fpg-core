import json
from pathlib import Path
from types import SimpleNamespace

from fpg_lab.m_series.ma2 import pipeline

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
    assert output["status"] == "failed"
    assert output["attempts"][0]["seed"] == 42
    assert output["floor_plan"] is None
    assert events
