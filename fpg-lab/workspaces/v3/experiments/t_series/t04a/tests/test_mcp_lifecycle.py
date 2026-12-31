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
