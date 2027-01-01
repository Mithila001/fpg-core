from pathlib import Path

from experiments.t_series.t04a.workspace_style import status_class
from infrastructure.evaluation import parse_requirements_json
from infrastructure.visualization import geometry_payload


def test_prepared_monitor_state_is_neutral_and_shows_only_trusted_boundary():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "valid_no_hallway.requirements.json"
    requirements = parse_requirements_json(fixture.read_text(encoding="utf-8"))

    payload = geometry_payload(None, requirements, "Waiting for external AI to start this experiment.")

    assert status_class("prepared") == "lab-accent"
    assert payload["rooms"] == []
    assert payload["openings"] == []
    assert payload["boundary"]
    assert payload["message"] == "Waiting for external AI to start this experiment."


def test_terminal_outcomes_keep_distinct_monitor_statuses():
    assert status_class("completed") == "t04-good"
    assert status_class("budget_exhausted") == "t04-warn"
    assert status_class("interrupted") == "t04-warn"
    assert status_class("failed") == "t04-bad"
