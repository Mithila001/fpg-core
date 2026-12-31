"""Focused checks for launch preparation and recorded evidence presentation."""

import tomllib

from experiments.t_series.t04a.manager import codex_configuration, monitor_url
from experiments.t_series.t04a.monitor import evidence_projection, mandatory_groups, official_score, quality_domains
from infrastructure.experiment_runtime import ExperimentConfig


def test_codex_configuration_matches_stdio_contract(tmp_path):
    config = ExperimentConfig("ai-test", tmp_path / "trusted inputs.json", tmp_path / "policy.toml",
                              target_quality_score=91.5, max_duration_seconds=42,
                              max_evaluations=6, recording_root=tmp_path / "records")
    interpreter = str(tmp_path / "python")
    parsed = tomllib.loads(codex_configuration(config, interpreter=interpreter, cwd=tmp_path))
    entry = parsed["mcp_servers"]["fpg_v3"]
    assert entry["command"] == interpreter
    assert entry["cwd"] == str(tmp_path.resolve())
    assert entry["args"][:2] == ["-m", "infrastructure.mcp_server"]
    args = dict(zip(entry["args"][2::2], entry["args"][3::2]))
    assert args == {
        "--experiment-id": "ai-test",
        "--requirements": str(config.requirements_path.resolve()),
        "--policy": str(config.policy_path.resolve()),
        "--target-quality-score": "91.5",
        "--max-duration-seconds": "42",
        "--max-evaluations": "6",
        "--recording-root": str(config.recording_root.resolve()),
    }
    assert not config.recording_root.exists()
    assert monitor_url("ai-test").endswith("/ai-experiments/ai-test")


def test_recorded_evidence_is_not_the_compact_ai_projection():
    mandatory = [{"rule_id": "DM-01", "status": "pass"}, {"rule_id": "CI-01", "status": "undetermined"}]
    rules = [{"rule_id": "SH-01", "status": "measured", "raw_score": 90}]
    evidence = {"result": {
        "rules": mandatory, "quality_rules": rules, "domain_scores": {"room_shape": 90},
        "domain_weights": {"room_shape": 1}, "quality_status": "incomplete",
        "measurements": {"quality_contributions": {"SH-01": {"effective_weight": 1}}},
    }}
    projected = evidence_projection(evidence)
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
