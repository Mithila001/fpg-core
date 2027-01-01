"""Focused checks for launch preparation and recorded evidence presentation."""

import tomllib
from pathlib import Path

from experiments.t_series.t04a.manager import _history_row, codex_configuration, monitor_url
from experiments.t_series.t04a.monitor import (
    evidence_projection,
    mandatory_groups,
    official_score,
    quality_domains,
    recorded_evaluation,
)
from experiments.t_series.t04a.ui import _evaluation_summary
from experiments.t_series.t04a.workspace_style import (
    experiment_launch_prompt,
    status_class,
    target_achievement_label,
)
from infrastructure.experiment_runtime import DEFAULT_RECORDING_ROOT


def test_codex_configuration_matches_stdio_contract(tmp_path):
    interpreter = str(tmp_path / "python")
    parsed = tomllib.loads(codex_configuration(interpreter=interpreter, cwd=tmp_path))
    entry = parsed["mcp_servers"]["fpg_v3"]
    assert entry["command"] == interpreter
    assert entry["cwd"] == str(tmp_path.resolve())
    assert entry["args"] == ["-m", "infrastructure.mcp_server"]
    assert entry["startup_timeout_sec"] == 60 and entry["tool_timeout_sec"] == 120
    custom = tmp_path / "recordings with spaces"
    custom_entry = tomllib.loads(codex_configuration(
        interpreter=interpreter, cwd=tmp_path, recording_root=custom
    ))["mcp_servers"]["fpg_v3"]
    assert custom_entry["args"] == ["-m", "infrastructure.mcp_server", "--recording-root", str(custom.resolve())]
    assert "--experiment-id" not in custom_entry["args"]
    default_entry = tomllib.loads(codex_configuration(
        interpreter=interpreter, cwd=tmp_path, recording_root=DEFAULT_RECORDING_ROOT
    ))["mcp_servers"]["fpg_v3"]
    assert default_entry["args"] == ["-m", "infrastructure.mcp_server"]
    assert monitor_url("ai-test").endswith("/ai-experiments/ai-test")


def test_windows_paths_with_spaces_round_trip_as_toml():
    interpreter = r"C:\Program Files\FPG Lab\.venv\Scripts\python.exe"
    cwd = Path(r"C:\Program Files\FPG Lab\workspaces\v3")
    root = Path(r"D:\Experiment Records\V3")
    entry = tomllib.loads(codex_configuration(
        interpreter=interpreter, cwd=cwd, recording_root=root
    ))["mcp_servers"]["fpg_v3"]
    assert entry["command"] == interpreter
    assert entry["cwd"] == str(cwd)
    assert entry["args"][-1] == str(root)


def test_acceptance_statuses_have_distinct_monitor_colors():
    assert status_class("accepted") == "t04-good"
    assert status_class("unacceptable") == "t04-bad"


def test_launch_prompt_states_objective_and_runtime_completion_conditions():
    prompt = experiment_launch_prompt("phase2-test")
    assert "phase2-test" in prompt
    assert "floor plan" in prompt
    assert "trusted FPG experiment environment" in prompt
    assert "Explore and refine candidates as needed" in prompt
    assert "runtime confirms" in prompt and "target is achieved" in prompt


def test_target_achievement_label_distinguishes_prepared_and_terminal_records():
    assert target_achievement_label("prepared", False) == "Target not evaluated"
    assert target_achievement_label("completed", True) == "Target achieved"
    assert target_achievement_label("budget_exhausted", False) == "Target not achieved"
    assert target_achievement_label("interrupted", None) == "Target unavailable"


def test_history_refresh_signature_changes_when_only_target_result_changes():
    record = {"experiment_id": "run-1", "status": "budget_exhausted", "target_achieved": False}
    achieved_record = {**record, "target_achieved": True}
    assert _history_row(record) != _history_row(achieved_record)


def test_recorded_evidence_is_not_the_compact_ai_projection():
    mandatory = [{"rule_id": "DM-01", "status": "pass"}, {"rule_id": "CI-01", "status": "undetermined"}]
    rules = [{"rule_id": "SH-01", "status": "measured", "raw_score": 90}]
    evidence = {"result": {
        "rules": mandatory, "quality_rules": rules, "domain_scores": {"room_shape": 90},
        "domain_weights": {"room_shape": 1}, "quality_status": "incomplete",
        "foundational": {"status": "pass"}, "critical": {"status": "pass"},
        "functional": {"status": "blocked"}, "final_score": None,
        "raw_functional_score": None, "acceptance_status": "undetermined",
        "provenance": {"evaluator_version": "3.0"},
        "measurements": {"quality_contributions": {"SH-01": {"effective_weight": 1}}},
    }}
    projected = evidence_projection(evidence)
    assert projected["evaluation"]["functional"]["status"] == "blocked"
    assert projected["evaluation"]["acceptance_status"] == "undetermined"
    assert projected["evaluator_version"] == "3.0"
    assert projected["quality"]["rules"] == rules
    assert projected["quality"]["weights"]["SH-01"]["effective_weight"] == 1
    failed, blocked, all_rules = mandatory_groups({}, evidence)
    assert failed == []
    assert blocked == [mandatory[1]]
    assert all_rules == mandatory
    assert quality_domains({}, evidence) == {"room_shape": 90}
    assert official_score({"validity": "undetermined", "quality_score": 90, "quality_score_available": True}) is None
    assert recorded_evaluation({"evaluation": {"final_score": 82}}, {}) == {"final_score": 82}


def test_compact_feedback_remains_readable_without_evidence():
    payload = {"mandatory": {"violations": [{"rule_id": "X"}],
                             "blocked_or_undetermined": [{"rule_id": "Y"}]}}
    failed, blocked, all_rules = mandatory_groups(payload, {})
    assert [r["rule_id"] for r in failed] == ["X"]
    assert [r["rule_id"] for r in blocked] == ["Y"]
    assert all_rules == []
    assert official_score({"validity": "valid", "quality_score": 0, "quality_score_available": True}) == 0


def test_manual_evaluation_summary_distinguishes_stages_and_score_roles():
    report = {"evaluation": {
        "foundational": {"status": "pass"},
        "critical": {"status": "fail", "reason": "one critical requirement failed"},
        "functional": {"status": "skipped", "reason": "critical evaluation did not establish acceptance"},
        "critical_satisfaction": 0.8,
        "critical_score_ceiling": 50,
        "raw_functional_score": None,
        "final_score": 40,
    }}
    summary = _evaluation_summary(report)
    assert summary == (
        "Foundational validation: pass",
        "Critical architectural acceptance: fail - one critical requirement failed",
        "Architectural acceptance: unavailable",
        "Functional quality: skipped - critical evaluation did not establish acceptance",
        "Restricted critical score: 40.00 / 100 (ceiling 50)",
        "Raw functional score: Unavailable",
        "Combined final score: 40.00 / 100",
    )

    report["evaluation"]["foundational"] = {"status": "blocked", "reason": "geometry incomplete"}
    report["evaluation"]["acceptance_status"] = "undetermined"
    report["evaluation"]["critical"] = {"status": "skipped", "reason": "foundation incomplete"}
    report["evaluation"]["functional"] = {"status": "blocked", "reason": "coverage incomplete"}
    incomplete = _evaluation_summary(report)
    assert incomplete[0] == "Foundational validation: incomplete (blocked) - geometry incomplete"
    assert incomplete[1] == "Critical architectural acceptance: skipped - foundation incomplete"
    assert incomplete[2] == "Architectural acceptance: undetermined"
    assert incomplete[3] == "Functional quality: incomplete (blocked) - coverage incomplete"
