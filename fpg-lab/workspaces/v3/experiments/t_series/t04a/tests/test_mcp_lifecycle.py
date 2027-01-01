import importlib
import inspect
import json
import sys
import types
from pathlib import Path

import pytest
from infrastructure.experiment_preparation import prepare_experiment
from infrastructure.experiment_runtime import ExperimentConfig


class FakeFastMCP:
    def __init__(self, name, instructions=None):
        self.name = name
        self.instructions = instructions
        self.tools = {}

    def tool(self, *, description):
        def register(function):
            self.tools[function.__name__] = function
            return function

        return register


@pytest.fixture
def mcp_server(monkeypatch):
    mcp = types.ModuleType("mcp")
    server = types.ModuleType("mcp.server")
    fastmcp = types.ModuleType("mcp.server.fastmcp")
    fastmcp.FastMCP = FakeFastMCP
    monkeypatch.setitem(sys.modules, "mcp", mcp)
    monkeypatch.setitem(sys.modules, "mcp.server", server)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fastmcp)
    sys.modules.pop("infrastructure.mcp_server", None)
    module = importlib.import_module("infrastructure.mcp_server")
    yield module
    sys.modules.pop("infrastructure.mcp_server", None)


def prepare(root, experiment_id):
    t04a = Path(__file__).resolve().parents[1]
    prepare_experiment(ExperimentConfig(
        experiment_id, t04a / "fixtures/valid_no_hallway.requirements.json",
        t04a / "configuration.default.toml", max_duration_seconds=60,
        max_evaluations=3, recording_root=root,
    ))


def test_stable_server_is_idle_and_exposes_explicit_ids(tmp_path, mcp_server):
    mcp = mcp_server
    server, sessions = mcp.create_mcp_server(recording_root=tmp_path / "records")
    assert server.name == "FPG V3" and "start_experiment" in server.instructions
    assert not (tmp_path / "records").exists()
    assert set(server.tools) == {
        "start_experiment", "get_task_context", "get_architectural_rules", "get_quality_preferences",
        "get_candidate_format", "get_area_budget", "get_room_dimensions", "get_opening_requirements",
        "analyze_partial_candidate", "get_opening_opportunities", "get_connectivity", "evaluate_candidate",
        "get_evaluation_details", "get_experiment_status", "complete_experiment", "terminate_experiment",
    }
    for name, function in server.tools.items():
        if name != "start_experiment":
            assert "experiment_id" in inspect.signature(function).parameters
    assert server.tools["start_experiment"]("missing")["status"] == "invalid_input"
    sessions.close()


def test_claims_reject_second_process_and_allow_sequential_runs(tmp_path, mcp_server):
    mcp = mcp_server
    root = tmp_path / "records"
    prepare(root, "first")
    prepare(root, "second")
    prepare(root, "untouched")
    first_server, first = mcp.create_mcp_server(recording_root=root)
    second_server, second = mcp.create_mcp_server(recording_root=root)
    started = first_server.tools["start_experiment"]("first")
    assert started["execution_status"]["status"] == "active"
    repeated = first_server.tools["start_experiment"]("first")
    assert repeated["execution_status"]["evaluation_count"] == 0
    assert second_server.tools["start_experiment"]("first")["error"]["code"] == "experiment_owned"
    assert first_server.tools["get_experiment_status"]("second")["error"]["code"] == "wrong_experiment_id"
    rejected = first_server.tools["complete_experiment"]("first")
    assert rejected["status"] == "unavailable" and rejected["data"]["status"] == "active"
    assert rejected["data"]["completion_reason"] == "target_not_achieved"
    assert rejected["data"]["further_exploration_permitted"]
    assert not rejected["data"]["best_accepted_candidate_available"]
    assert rejected["data"]["target_metric"] == "raw_functional_score"
    assert first_server.tools["terminate_experiment"]("first", " ")["status"] == "invalid_input"
    assert (root / "first/.execution.lock").exists()
    assert second_server.tools["start_experiment"]("first")["error"]["code"] == "experiment_owned"
    assert first_server.tools["evaluate_candidate"]("first", "{}")
    assert first_server.tools["terminate_experiment"]("first", "Host cannot continue")['data']['status'] == 'interrupted'
    assert not (root / "first/.execution.lock").exists()
    assert first_server.tools["start_experiment"]("first")["error"]["code"] == "experiment_interrupted"
    assert first_server.tools["start_experiment"]("second")["execution_status"]["status"] == "active"
    first.close()
    assert json.loads((root / "second/experiment.json").read_text(encoding="utf-8"))["status"] == "interrupted"
    assert json.loads((root / "untouched/experiment.json").read_text(encoding="utf-8"))["status"] == "prepared"
    second.close()


def test_start_response_identity_and_missing_snapshot_error(tmp_path, mcp_server):
    root = tmp_path / "records"
    prepare(root, "ready")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    response = server.tools["start_experiment"]("ready")
    assert response["capability"] == "start_experiment"
    assert response["status"] == "ok"
    server.tools["terminate_experiment"]("ready", "Host cannot continue")
    prepare(root, "missing-input")
    (root / "missing-input/trusted_inputs/policy.toml").unlink()
    failure = server.tools["start_experiment"]("missing-input")
    assert failure["error"]["code"] == "missing_trusted_snapshot"
    sessions.close()


def test_completion_after_target_releases_claim_and_persists_best(tmp_path, monkeypatch, mcp_server):
    from infrastructure.ai_communication.contracts import OperationStatus, Response

    root = tmp_path / "records"
    prepare(root, "success")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    server.tools["start_experiment"]("success")
    monkeypatch.setattr(mcp_server.ai, "evaluate_candidate", lambda context, document: Response(
        "evaluate_candidate", context.id, OperationStatus.OK, data={
            "validity": "valid", "acceptance_status": "accepted",
            "evaluation": {"raw_functional_score": 95, "final_score": 95},
            "quality": {"score": 95, "score_availability": "available"},
        }))
    candidate = (Path(__file__).resolve().parents[1] / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    server.tools["evaluate_candidate"]("success", candidate)
    result = server.tools["complete_experiment"]("success")
    assert result["status"] == "ok" and result["data"]["target_achieved"]
    saved = json.loads((root / "success/experiment.json").read_text(encoding="utf-8"))
    assert saved["status"] == "completed" and saved["best_candidate"]["quality_score"] == 95
    assert not (root / "success/.execution.lock").exists()
    sessions.close()


def test_budget_exhaustion_releases_claim_and_keeps_terminal_outcome(tmp_path, mcp_server):
    root = tmp_path / "records"
    prepare(root, "exhausted")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    tools = server.tools
    tools["start_experiment"]("exhausted")
    for _ in range(3):
        tools["evaluate_candidate"]("exhausted", "{}")
    assert not (root / "exhausted/.execution.lock").exists()
    result = tools["complete_experiment"]("exhausted")
    assert result["status"] == "unavailable"
    assert result["data"]["status"] == "budget_exhausted"
    assert not result["data"]["target_achieved"]
    assert len(json.loads((root / "exhausted/experiment.json").read_text(encoding="utf-8"))["evaluations"]) == 3
    sessions.close()


def test_candidate_reference_is_accepted_by_mcp_and_still_consumes_evaluation(tmp_path, mcp_server):
    root = tmp_path / "records"
    prepare(root, "candidate-reference")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    tools = server.tools
    tools["start_experiment"]("candidate-reference")
    candidate = (Path(__file__).resolve().parents[1] / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")

    direct = tools["evaluate_candidate"]("candidate-reference", candidate)
    reference = direct["data"]["candidate_reference"]
    reused = tools["evaluate_candidate"]("candidate-reference", None, reference)

    assert reused["data"]["candidate_fingerprint"] == direct["data"]["candidate_fingerprint"]
    assert tools["get_experiment_status"]("candidate-reference")["data"]["evaluation_count"] == 2
    sessions.close()


def test_failed_claim_write_is_structured_and_removes_own_marker(tmp_path, monkeypatch, mcp_server):
    root = tmp_path / "records"
    prepare(root, "claim-failure")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    def fail_flush(_descriptor):
        raise OSError("disk full")

    monkeypatch.setattr(mcp_server.os, "fsync", fail_flush)

    response = server.tools["start_experiment"]("claim-failure")

    assert response["status"] == "invalid_input"
    assert response["error"]["code"] == "execution_claim_failed"
    assert not (root / "claim-failure/.execution.lock").exists()
    sessions.close()


def test_prepared_runs_execute_sequentially_through_mcp_tools(tmp_path, mcp_server):
    from infrastructure.experiment_history import ExperimentHistory

    root = tmp_path / "records"
    prepare(root, "run-a")
    prepare(root, "run-b")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    tools = server.tools
    tools["start_experiment"]("run-a")
    candidate = (Path(__file__).resolve().parents[1] / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    evaluated = tools["evaluate_candidate"]("run-a", candidate)
    assert evaluated["status"] == "ok"
    assert tools["get_experiment_status"]("run-a")["data"]["evaluation_count"] == 1
    tools["terminate_experiment"]("run-a", "Host cannot continue")
    history = ExperimentHistory(root)
    saved_a = history.load("run-a")
    assert saved_a["status"] == "interrupted" and len(saved_a["evaluations"]) == 1
    (root / "run-a/.execution.lock").touch()
    assert tools["start_experiment"]("run-a")["error"]["code"] == "experiment_interrupted"
    tools["start_experiment"]("run-b")
    assert tools["get_experiment_status"]("run-b")["data"]["status"] == "active"
    assert history.load("run-a") == saved_a
    sessions.close()
