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
        "get_evaluation_details", "get_experiment_status", "complete_experiment",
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
    first_server.tools["complete_experiment"]("first")
    assert first_server.tools["start_experiment"]("first")["error"]["code"] == "experiment_already_completed"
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
    server.tools["complete_experiment"]("ready")
    prepare(root, "missing-input")
    (root / "missing-input/trusted_inputs/policy.toml").unlink()
    failure = server.tools["start_experiment"]("missing-input")
    assert failure["error"]["code"] == "missing_trusted_snapshot"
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
    tools["complete_experiment"]("run-a")
    history = ExperimentHistory(root)
    saved_a = history.load("run-a")
    assert saved_a["status"] == "completed" and len(saved_a["evaluations"]) == 1
    (root / "run-a/.execution.lock").touch()
    assert tools["start_experiment"]("run-a")["error"]["code"] == "experiment_already_completed"
    tools["start_experiment"]("run-b")
    assert tools["get_experiment_status"]("run-b")["data"]["status"] == "active"
    assert history.load("run-a") == saved_a
    sessions.close()
