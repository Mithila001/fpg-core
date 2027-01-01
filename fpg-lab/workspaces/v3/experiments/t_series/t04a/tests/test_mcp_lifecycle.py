import importlib
import inspect
import asyncio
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
    from infrastructure.ai_communication.contracts import CommunicationError, OperationStatus, Response

    root = tmp_path / "records"
    prepare(root, "success")
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    server.tools["start_experiment"]("success")
    monkeypatch.setattr(mcp_server.ai, "evaluate_candidate", lambda context, candidate_document=None: Response(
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


def test_mcp_interactions_summarize_one_event_per_external_handler(tmp_path, monkeypatch, mcp_server):
    from infrastructure.ai_communication.contracts import CommunicationError, OperationStatus, Response
    from infrastructure.experiment_history import ExperimentHistory

    root = tmp_path / "records"
    experiment_id = "observed"
    prepare(root, experiment_id)
    server, sessions = mcp_server.create_mcp_server(recording_root=root)
    tools = server.tools
    started = tools["start_experiment"](experiment_id)

    assert started["data"]["resolved_mandatory_constraints"]["opening_design"]["dimensions_by_role_and_kind"]

    rule_response = tools["get_architectural_rules"](experiment_id, rule_ids=["SH-01"])
    assert rule_response["status"] == "ok"
    assert tools["get_architectural_rules"](experiment_id, rule_ids=["SH-01"])["status"] == "ok"

    missing_candidate = tools["evaluate_candidate"](experiment_id)
    invalid_reference = tools["evaluate_candidate"](experiment_id, candidate_reference="invalid-reference")
    assert missing_candidate["status"] == "invalid_input"
    assert invalid_reference["status"] == "invalid_input"
    assert tools["get_experiment_status"](experiment_id)["data"]["evaluation_count"] == 0

    unavailable = tools["get_opening_requirements"](experiment_id, roles=["connection"], kinds=["window"])
    assert unavailable["status"] == "unavailable"
    with monkeypatch.context() as patch:
        patch.setattr(mcp_server.ai, "get_opening_requirements", lambda context, **kwargs: Response(
            "get_opening_requirements", context.id, OperationStatus.INTERNAL_ERROR,
            error=CommunicationError("internal_error", "Controlled failure"),
        ))
        assert tools["get_opening_requirements"](experiment_id)["status"] == "internal_error"

    candidate = (Path(__file__).resolve().parents[1] /
                 "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
    direct = tools["analyze_partial_candidate"](experiment_id, candidate)
    reference = direct["data"]["candidate_reference"]
    reused = tools["analyze_partial_candidate"](experiment_id, candidate_reference=reference)
    assert reused["data"]["candidate_fingerprint"] == direct["data"]["candidate_fingerprint"]

    monkeypatch.setattr(mcp_server.ai, "evaluate_candidate", lambda context, candidate_document=None: Response(
        "evaluate_candidate", context.id, OperationStatus.OK, data={
            "validity": "valid", "acceptance_status": "accepted",
            "evaluation": {"raw_functional_score": 50, "final_score": 70},
            "quality": {"score": 50, "score_availability": "available"},
        }))
    evaluated = tools["evaluate_candidate"](experiment_id, candidate_reference=reference)
    assert evaluated["execution_status"]["evaluation_count"] == 1
    assert evaluated["execution_status"]["best_accepted_candidate_available"]
    assert not evaluated["execution_status"]["target_achieved"]

    rejected = tools["complete_experiment"](experiment_id)
    assert rejected["data"]["completion_accepted"] is False
    assert rejected["data"]["status"] == "active"
    status = tools["get_experiment_status"](experiment_id)
    assert status["data"]["evaluation_count"] == 1
    stop_reason = "Controlled test finished — fixture"
    ended = tools["terminate_experiment"](experiment_id, stop_reason)
    assert ended["data"]["status"] == "interrupted"

    aggregate = json.loads((root / experiment_id / "mcp_interactions.json").read_text(encoding="utf-8"))
    assert aggregate["total"] == 14
    assert aggregate["successful"] == 9
    assert aggregate["errors"] == 1
    assert aggregate["unavailable"] == 1
    assert aggregate["by_outcome"]["unavailable"] == 2
    assert aggregate["by_outcome"]["internal_error"] == 1
    assert sum(aggregate[key] for key in ("successful", "rejected", "errors", "unavailable")) == aggregate["total"]
    assert aggregate["by_capability"] == {
        "start_experiment": 1,
        "get_architectural_rules": 2,
        "get_opening_requirements": 2,
        "analyze_partial_candidate": 2,
        "evaluate_candidate": 3,
        "complete_experiment": 1,
        "get_experiment_status": 2,
        "terminate_experiment": 1,
    }
    assert aggregate["repeated_requests"] == 2
    assert aggregate["direct_candidate_requests"] == 1
    assert aggregate["reference_candidate_requests"] == 3
    assert aggregate["rejected_completions"] == 1
    assert aggregate["rejected"] == 3
    assert aggregate["request_bytes"] > 0 and aggregate["response_bytes"] > 0

    history = ExperimentHistory(root)
    summary = history.observability_summary(experiment_id)
    assert summary["interactions"] == aggregate
    assert summary["exploration"]["evaluations_consumed"] == 1
    assert summary["exploration"]["distinct_candidates"] == 1
    events = history.activity(experiment_id, limit=100)
    interactions = [item for item in events if item.get("event") == "mcp_interaction"]
    assert len(interactions) == aggregate["total"]
    assert sum(item["request_bytes"] for item in interactions) == aggregate["request_bytes"]
    assert sum(item["response_bytes"] for item in interactions) == aggregate["response_bytes"]
    assert all(item["request_bytes"] > 0 for item in interactions)

    def payload_size(value):
        serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return len(serialized.encode("utf-8"))

    assert interactions[0]["request_bytes"] == payload_size({"experiment_id": experiment_id})
    assert interactions[0]["response_bytes"] == payload_size(started)
    assert interactions[-1]["request_bytes"] == payload_size({
        "experiment_id": experiment_id, "reason": stop_reason,
    })
    evaluation_event = next(item for item in interactions
                            if item["capability"] == "evaluate_candidate" and item["operation_status"] == "ok")
    assert evaluation_event["response_bytes"] == payload_size(evaluated)

    from infrastructure import experiment_runtime

    monkeypatch.setattr(experiment_runtime, "_MAX_ACTIVITY_BYTES", 1)
    monkeypatch.setattr(experiment_runtime, "_MAX_ACTIVITY_EVENTS", 2)
    tools["get_experiment_status"](experiment_id)
    tools["get_experiment_status"](experiment_id)
    retained = history.activity(experiment_id, limit=100)
    assert len(retained) == 2
    lifetime = history.observability_summary(experiment_id)["interactions"]
    assert lifetime["total"] == aggregate["total"] + 2
    assert lifetime["repeated_requests"] == aggregate["repeated_requests"] + 2
    assert lifetime["request_bytes"] == aggregate["request_bytes"] + 2 * interactions[0]["request_bytes"]
    assert lifetime["rejected_completions"] == aggregate["rejected_completions"]
    sessions.close()


def test_installed_mcp_sdk_preserves_candidate_text_and_reference_strings(tmp_path):
    pytest.importorskip("mcp.shared.memory")
    from mcp.shared.memory import create_connected_server_and_client_session

    import infrastructure

    sys.modules.pop("infrastructure.mcp_server", None)
    if hasattr(infrastructure, "mcp_server"):
        delattr(infrastructure, "mcp_server")
    mcp = importlib.import_module("infrastructure.mcp_server")

    root = tmp_path / "records"
    experiment_id = "sdk-wire"
    prepare(root, experiment_id)
    server, sessions = mcp.create_mcp_server(recording_root=root)
    candidate = (Path(__file__).resolve().parents[1] /
                 "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")

    async def exercise_client():
        async with create_connected_server_and_client_session(server) as client:
            started = await client.call_tool("start_experiment", {"experiment_id": experiment_id})
            assert started.structuredContent["execution_status"]["status"] == "active"

            evaluated = await client.call_tool("evaluate_candidate", {
                "experiment_id": experiment_id,
                "candidate_document": candidate,
            })
            assert evaluated.structuredContent["status"] == "ok"

            invalid_reference = await client.call_tool("evaluate_candidate", {
                "experiment_id": experiment_id,
                "candidate_document": None,
                "candidate_reference": "null",
            })
            assert invalid_reference.structuredContent["error"]["code"] == "invalid_candidate_reference"

    try:
        asyncio.run(exercise_client())
        assert sessions.session is not None
        assert sessions.session.status()["evaluation_count"] == 1
        aggregate = json.loads((root / experiment_id / "mcp_interactions.json").read_text(encoding="utf-8"))
        assert aggregate["by_capability"]["evaluate_candidate"] == 2
        assert aggregate["reference_candidate_requests"] == 1
        assert aggregate["rejected"] == 1
    finally:
        sessions.close()
