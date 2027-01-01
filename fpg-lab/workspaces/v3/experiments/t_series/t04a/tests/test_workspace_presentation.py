"""Focused checks for launch preparation and recorded evidence presentation."""

import tomllib
from pathlib import Path

from experiments.t_series.t04a.manager import codex_configuration, monitor_url
from experiments.t_series.t04a.monitor import (
    evidence_projection,
    mandatory_groups,
    official_score,
    quality_domains,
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


def test_recorded_evidence_is_not_the_compact_ai_projection():
    mandatory = [{"rule_id": "DM-01", "status": "pass"}, {"rule_id": "CI-01", "status": "undetermined"}]
    rules = [{"rule_id": "SH-01", "status": "measured", "raw_score": 90}]
    evidence = {"result": {
        "rules": mandatory, "quality_rules": rules, "domain_scores": {"room_shape": 90},
        "domain_weights": {"room_shape": 1}, "quality_status": "incomplete",
        "foundational": {"status": "pass"}, "critical": {"status": "pass"},
        "functional": {"status": "blocked"}, "final_score": None,
        "provenance": {"evaluator_version": "3.0"},
        "measurements": {"quality_contributions": {"SH-01": {"effective_weight": 1}}},
    }}
    projected = evidence_projection(evidence)
    assert projected["evaluation"]["functional"]["status"] == "blocked"
    assert projected["evaluator_version"] == "3.0"
    assert projected["quality"]["rules"] == rules
    assert projected["quality"]["weights"]["SH-01"]["effective_weight"] == 1
    failed, blocked, all_rules = mandatory_groups({}, evidence)
    assert failed == []
    assert blocked == [mandatory[1]]
    assert all_rules == mandatory
    assert quality_domains({}, evidence) == {"room_shape": 90}
    assert official_score({"validity": "undetermined", "quality_score": 90, "quality_score_available": True}) is None


def test_compact_feedback_remains_readable_without_evidence():
    payload = {"mandatory": {"violations": [{"rule_id": "X"}],
                             "blocked_or_undetermined": [{"rule_id": "Y"}]}}
    failed, blocked, all_rules = mandatory_groups(payload, {})
    assert [r["rule_id"] for r in failed] == ["X"]
    assert [r["rule_id"] for r in blocked] == ["Y"]
    assert all_rules == []
    assert official_score({"validity": "valid", "quality_score": 0, "quality_score_available": True}) == 0
