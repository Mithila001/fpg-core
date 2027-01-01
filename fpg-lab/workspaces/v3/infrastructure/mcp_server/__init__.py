"""Stable stdio MCP adapter for prepared trusted V3 AI experiments."""

from __future__ import annotations

import argparse
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from infrastructure import ai_communication as ai
from infrastructure.ai_communication import TaskContext, create_task_context
from infrastructure.ai_communication.evaluation import detailed_evaluation_record
from infrastructure.evaluation import (
    load_policy_file,
    parse_requirements_json,
    parse_requirements_toml,
)
from infrastructure.experiment_preparation import load_prepared_experiment
from infrastructure.experiment_runtime import ExperimentConfig, ExperimentSession, recording_root

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - depends on optional extra
    raise ImportError("The V3 MCP server requires the optional MCP SDK. Install it with `python -m pip install 'fpg-lab[mcp]'`.") from exc

_LOG = logging.getLogger(__name__)
_DEFAULTS = Path(__file__).resolve().parents[2] / "experiments" / "t_series" / "t04a"
_RECORDING_DEFAULT = recording_root()
_INSTRUCTIONS = """Produce an architecturally accepted floor plan meeting the experiment's configured quality target.
Initialize with start_experiment and use its trusted task definition and candidate format. Include the experiment ID in task-bound calls; requirements, policy and budgets cannot be changed by the participant.
Design and explore independently. Address foundational and critical failures, and use evaluation feedback to refine candidates. Architectural assistance is optional. An unsuccessful candidate is not a reason to stop while meaningful exploration remains possible.
Call complete_experiment only when the runtime confirms the objective is achieved. Report exhausted budgets accurately; use terminate_experiment with a reason only for a genuine blocker preventing meaningful execution, not ordinary candidate failures."""


def _load_trusted_context(requirements_path: Path, policy_path: Path) -> tuple[TaskContext, dict[str, Any]]:
    text = requirements_path.read_text(encoding="utf-8")
    if requirements_path.suffix.lower() == ".json":
        requirements = parse_requirements_json(text)
    elif requirements_path.suffix.lower() == ".toml":
        requirements = parse_requirements_toml(text)
    else:
        raise ValueError("requirements file must use .json or .toml")
    policy = load_policy_file(policy_path)
    context = create_task_context(requirements, policy)
    return context, {
        "requirements_source": str(requirements_path.resolve()),
        "requirements_format": requirements_path.suffix.lower().lstrip("."),
        "policy_source": str(policy_path.resolve()), "policy_profile_id": policy.profile_id,
        "policy_fingerprint": policy.fingerprint, "context_id": context.id,
        "evaluator_version": context.evaluator_version, "schema_version": context.schema_version,
    }


def _lifecycle_error(operation: str, code: str, message: str) -> dict[str, Any]:
    return {"capability": operation, "task_context_id": None, "status": "invalid_input",
            "error": {"code": code, "message": message, "fields": ["experiment_id"]}}


class _Sessions:
    """Own at most one session and its filesystem claim in this MCP process."""

    def __init__(self, recording_root: Path, legacy: ExperimentSession | None = None):
        self.root = Path(recording_root).expanduser().resolve()
        self.lock = threading.RLock()
        self.session = legacy
        self.claim: Path | None = None
        self.claim_identity: tuple[int, int] | None = None

    def start(self, experiment_id: str) -> dict[str, Any]:
        with self.lock:
            try:
                # Config validation is the shared ID validation boundary.
                ExperimentConfig(experiment_id, Path(""), Path(""), recording_root=self.root)
            except (TypeError, ValueError) as exc:
                return _lifecycle_error("start_experiment", "invalid_experiment_id", str(exc))
            if self.session is not None:
                if self.session.config.experiment_id == experiment_id:
                    current_status = self.session.status()["status"]
                    if current_status == "active":
                        return self._start_response(self.session)
                    self._release_claim()
                    code = {
                        "completed": "experiment_already_completed",
                        "budget_exhausted": "experiment_budget_exhausted",
                        "interrupted": "experiment_interrupted",
                        "failed": "experiment_failed",
                    }.get(current_status, "experiment_not_startable")
                    return _lifecycle_error("start_experiment", code,
                                            f"Experiment is {current_status} and cannot be restarted.")
                if self.session.status()["status"] == "active":
                    return _lifecycle_error("start_experiment", "another_experiment_active",
                                            f"Experiment {self.session.config.experiment_id} is still active.")
                self._release_claim()
                self.session = None
            existing_claim = self.root / experiment_id / ".execution.lock"
            try:
                prepared = load_prepared_experiment(experiment_id, self.root)
            except FileNotFoundError as exc:
                directory = self.root / experiment_id
                record_path = directory / "experiment.json"
                if not directory.exists():
                    code = "unknown_experiment"
                elif not record_path.exists():
                    code = "corrupted_experiment_record"
                elif "trusted_inputs" in str(exc) or "requirements." in str(exc) or "policy.toml" in str(exc):
                    code = "missing_trusted_snapshot"
                else:
                    code = "corrupted_experiment_record"
                return _lifecycle_error("start_experiment", code, str(exc))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                try:
                    persisted_status = json.loads((self.root / experiment_id / "experiment.json").read_text(encoding="utf-8")).get("status")
                except (OSError, ValueError, AttributeError):
                    persisted_status = None
                code = {
                    "completed": "experiment_already_completed",
                    "budget_exhausted": "experiment_budget_exhausted",
                    "interrupted": "experiment_interrupted",
                    "failed": "experiment_failed",
                }.get(persisted_status, "corrupted_prepared_experiment")
                if persisted_status == "active":
                    code = "experiment_owned" if existing_claim.exists() else "experiment_not_startable"
                return _lifecycle_error("start_experiment", code, str(exc))
            if existing_claim.exists():
                return _lifecycle_error("start_experiment", "experiment_owned", "Another process owns this experiment.")
            claim = self.root / experiment_id / ".execution.lock"
            descriptor = None
            created_identity = None
            try:
                descriptor = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                stat = os.fstat(descriptor)
                created_identity = (stat.st_dev, stat.st_ino)
                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                    descriptor = None
                    stream.write(str(os.getpid()))
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                return _lifecycle_error("start_experiment", "experiment_owned", "Another process owns this experiment.")
            except OSError as exc:
                if descriptor is not None:
                    try:
                        os.close(descriptor)
                    except OSError:
                        pass
                self._remove_claim(claim, created_identity)
                return _lifecycle_error("start_experiment", "execution_claim_failed", str(exc))
            try:
                # Reload after the claim; never trust the pre-claim state check.
                prepared = load_prepared_experiment(experiment_id, self.root)
                if prepared.config.max_duration_seconds <= 0 or prepared.config.max_evaluations <= 0:
                    raise ValueError("experiment budget is exhausted")
                session = ExperimentSession.activate_prepared(
                    prepared.context, prepared.config, prepared.provenance, prepared.record, claim,
                    evidence_provider=lambda evaluation_id: detailed_evaluation_record(prepared.context, evaluation_id),
                )
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                self._remove_claim(claim, created_identity)
                status = getattr(locals().get("prepared"), "record", {}).get("status")
                code = {"completed": "experiment_already_completed", "budget_exhausted": "experiment_budget_exhausted",
                        "interrupted": "experiment_interrupted", "failed": "experiment_failed"}.get(
                            status, "corrupted_prepared_experiment")
                return _lifecycle_error("start_experiment", code, str(exc))
            except Exception:
                self._remove_claim(claim, created_identity)
                return _lifecycle_error("start_experiment", "experiment_initialization_failed", "Experiment initialization failed.")
            self.session, self.claim = session, claim
            self.claim_identity = created_identity
            return self._start_response(session)

    @staticmethod
    def _start_response(session: ExperimentSession) -> dict[str, Any]:
        response = session.call("get_task_context", ai.get_task_context).to_dict()
        response["capability"] = "start_experiment"
        if response.get("status") != "ok":
            return response
        format_response = session.call("get_candidate_format", ai.get_candidate_format)
        if format_response.status != ai.OperationStatus.OK:
            return format_response.to_dict() | {"capability": "start_experiment"}
        task_data = response.get("data") or {}
        task_data["candidate_format"] = format_response.data
        response["data"] = task_data
        response["execution_status"] = session.status()
        return response

    def resolve(self, experiment_id: str, operation: str) -> ExperimentSession | dict[str, Any]:
        try:
            ExperimentConfig(experiment_id, Path(""), Path(""), recording_root=self.root)
        except (TypeError, ValueError) as exc:
            return _lifecycle_error(operation, "invalid_experiment_id", str(exc))
        with self.lock:
            session = self.session
            if session is None:
                return _lifecycle_error(operation, "experiment_not_started", "Call start_experiment for this ID first.")
            if session.config.experiment_id != experiment_id:
                return _lifecycle_error(operation, "wrong_experiment_id", "This MCP process owns a different experiment.")
            return session

    def invoke(self, experiment_id: str, name: str, operation, *args, **kwargs) -> dict[str, Any]:
        with self.lock:
            session = self.resolve(experiment_id, name)
            if isinstance(session, dict):
                return session
            try:
                return session.call(name, operation, *args, **kwargs).to_dict()
            finally:
                if session.status()["status"] != "active":
                    self._release_claim()

    def status(self, experiment_id: str) -> dict[str, Any]:
        with self.lock:
            session = self.resolve(experiment_id, "get_experiment_status")
            if isinstance(session, dict):
                return session
            status = session.status()
            if status["status"] != "active":
                self._release_claim()
            return ai.Response("get_experiment_status", session.context.id, ai.OperationStatus.OK,
                               data=status).to_dict()

    def complete(self, experiment_id: str, note: str | None) -> dict[str, Any]:
        with self.lock:
            session = self.resolve(experiment_id, "complete_experiment")
            if isinstance(session, dict):
                return session
            decision = session.complete(note)
            response = ai.Response("complete_experiment", session.context.id,
                                   ai.OperationStatus.OK if decision["completion_accepted"] else ai.OperationStatus.UNAVAILABLE,
                                   data=decision).to_dict()
            if decision["status"] != "active":
                self._release_claim()
        return response

    def terminate(self, experiment_id: str, reason: str) -> dict[str, Any]:
        with self.lock:
            session = self.resolve(experiment_id, "terminate_experiment")
            if isinstance(session, dict):
                return session
            if not isinstance(reason, str) or not reason.strip():
                return {"capability": "terminate_experiment", "task_context_id": session.context.id,
                        "status": "invalid_input", "error": {"code": "invalid_reason",
                        "message": "Provide a reason for the genuine execution blocker.", "fields": ["reason"]}}
            session.terminate(reason)
            status = session.status()
            if status["status"] != "active":
                self._release_claim()
            return ai.Response("terminate_experiment", session.context.id, ai.OperationStatus.OK, data=status).to_dict()

    def _release_claim(self) -> None:
        if self.claim is not None:
            self._remove_claim(self.claim, self.claim_identity)
            self.claim = None
            self.claim_identity = None

    @staticmethod
    def _remove_claim(path: Path, identity: tuple[int, int] | None) -> None:
        if identity is None:
            return
        try:
            stat = path.stat()
            if (stat.st_dev, stat.st_ino) == identity:
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            _LOG.exception("Could not release this process's incomplete experiment claim")

    def close(self, failure: str | None = None) -> None:
        with self.lock:
            try:
                if self.session is not None:
                    if failure:
                        self.session.fail(failure)
                    elif self.session.status()["status"] == "active":
                        self.session.interrupt()
            finally:
                self._release_claim()


def create_mcp_server(
    *, recording_root: Path | None = None, experiment_id: str | None = None,
    requirements_path: Path | None = None, policy_path: Path | None = None,
    target_quality_score: float = 90, max_duration_seconds: int = 1200, max_evaluations: int = 30,
) -> tuple[FastMCP, _Sessions]:
    """Build a stable server; optional complete legacy args bind the transitional fixed session."""
    root = Path(recording_root or _RECORDING_DEFAULT)
    legacy = None
    if experiment_id is not None:
        if requirements_path is None or policy_path is None:
            raise ValueError("legacy mode requires experiment_id, requirements_path, and policy_path")
        context, provenance = _load_trusted_context(Path(requirements_path), Path(policy_path))
        config = ExperimentConfig(experiment_id, Path(requirements_path), Path(policy_path), target_quality_score,
                                  max_duration_seconds, max_evaluations, root)
        legacy = ExperimentSession(context, config, provenance,
                                   evidence_provider=lambda ev_id: detailed_evaluation_record(context, ev_id))
    sessions = _Sessions(root, legacy)
    server = FastMCP("FPG V3", instructions=_INSTRUCTIONS)

    @server.tool(description="Start a persisted prepared experiment by ID. Loads trusted task and fixed budgets; call before any other task-bound tool.")
    def start_experiment(experiment_id: str) -> dict[str, Any]:
        return sessions.start(experiment_id)

    @server.tool(description="Get the trusted task definition for the active experiment ID. Use get_candidate_format for the complete candidate schema. Requires start_experiment first.")
    def get_task_context(experiment_id: str) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_task_context", ai.get_task_context)

    @server.tool(description="Retrieve registered mandatory or quality rules using optional selectors. Requires the matching active experiment ID.")
    def get_architectural_rules(experiment_id: str, rule_ids: list[str] | None = None, topics: list[str] | None = None,
                                room_ids: list[str] | None = None, room_types: list[str] | None = None,
                                classification: str | None = None) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_architectural_rules", ai.get_architectural_rules,
                               rule_ids=rule_ids or (), topics=topics or (), room_ids=room_ids or (),
                               room_types=room_types or (), classification=classification)

    @server.tool(description="Retrieve applicable quality preferences filtered by topic or room; requires the matching active experiment ID.")
    def get_quality_preferences(experiment_id: str, topics: list[str] | None = None, room_ids: list[str] | None = None,
                                room_types: list[str] | None = None) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_quality_preferences", ai.get_quality_preferences,
                               topics=topics or (), room_ids=room_ids or (), room_types=room_types or ())

    @server.tool(description="Retrieve the accepted complete candidate JSON schema and limits; requires the matching active experiment ID.")
    def get_candidate_format(experiment_id: str, detail: str = "compact") -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_candidate_format", ai.get_candidate_format, detail=detail)

    @server.tool(description="Compare trusted room area demand with capacity; necessary condition only. Requires the matching active experiment ID.")
    def get_area_budget(experiment_id: str, targets: list[float] | None = None) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_area_budget", ai.get_area_budget, targets=targets or ())

    @server.tool(description="Find isolated rectangular dimension examples for a required room. Requires the matching active experiment ID.")
    def get_room_dimensions(experiment_id: str, room_id: str, fixed_width: float | None = None, fixed_length: float | None = None,
                            target_area: float | None = None, max_extent: dict[str, float] | list[float] | None = None,
                            detail: str = "compact") -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_room_dimensions", ai.get_room_dimensions, room_id, fixed_width=fixed_width,
                               fixed_length=fixed_length, target_area=target_area, max_extent=max_extent, detail=detail)

    @server.tool(description="Retrieve trusted opening kinds, roles, dimensions and compatibility. Requires the matching active experiment ID.")
    def get_opening_requirements(experiment_id: str, roles: list[str] | None = None, kinds: list[str] | None = None,
                                 room_types: list[str] | None = None, detail: str = "compact") -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_opening_requirements", ai.get_opening_requirements,
                               roles=roles or (), kinds=kinds or (), room_types=room_types or (), detail=detail)

    @server.tool(description="Measure geometry in an incomplete candidate; does not establish whole-plan validity. Requires the matching active experiment ID.")
    def analyze_partial_candidate(experiment_id: str, candidate_document: str, room_ids: list[str] | None = None,
                                  room_pairs: list[list[str]] | None = None, topics: list[str] | None = None,
                                  include_remaining_space: bool = False) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "analyze_partial_candidate", ai.analyze_partial_candidate, candidate_document,
                               room_ids=room_ids, room_pairs=room_pairs, topics=topics,
                               include_remaining_space=include_remaining_space)

    @server.tool(description="Find bounded wall intervals for a requested opening with local limitations. Requires the matching active experiment ID.")
    def get_opening_opportunities(experiment_id: str, candidate_document: str, role: str, kind: str | None = None,
                                  room_ids: list[str] | None = None, room_pairs: list[list[str]] | None = None,
                                  width: float | None = None, max_segments: int = 128) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_opening_opportunities", ai.get_opening_opportunities, candidate_document,
                               role=role, kind=kind, room_ids=room_ids or (), room_pairs=room_pairs or (),
                               width=width, max_segments=max_segments)

    @server.tool(description="Analyze adjacency, openings and clearance without unsupported completeness claims. Requires the matching active experiment ID.")
    def get_connectivity(experiment_id: str, candidate_document: str) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_connectivity", ai.get_connectivity, candidate_document)

    @server.tool(description="Submit one complete candidate document to the canonical evaluator. Each submission consumes one evaluation. Requires the matching active experiment ID.")
    def evaluate_candidate(experiment_id: str, candidate_document: str) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "evaluate_candidate", ai.evaluate_candidate, candidate_document)

    @server.tool(description="Retrieve selected evidence without re-evaluation, including after budget expiry. Requires the matching active experiment ID.")
    def get_evaluation_details(experiment_id: str, evaluation_id: str, rule_ids: list[str] | None = None,
                               finding_refs: list[str] | None = None, room_ids: list[str] | None = None,
                               opening_ids: list[str] | None = None, domains: list[str] | None = None,
                               classification: str | None = None) -> dict[str, Any]:
        return sessions.invoke(experiment_id, "get_evaluation_details", ai.get_evaluation_details, evaluation_id,
                               rule_ids=rule_ids or (), finding_refs=finding_refs or (), room_ids=room_ids or (),
                               opening_ids=opening_ids or (), domains=domains or (), classification=classification)

    @server.tool(description="Return elapsed time, remaining budgets, best valid score and target status. Requires the matching initialized experiment ID.")
    def get_experiment_status(experiment_id: str) -> dict[str, Any]:
        return sessions.status(experiment_id)

    @server.tool(description="Request successful completion after an accepted candidate reaches the configured target. A rejected request leaves an eligible experiment active.")
    def complete_experiment(experiment_id: str, note: str | None = None) -> dict[str, Any]:
        return sessions.complete(experiment_id, note)

    @server.tool(description="End execution unsuccessfully for a genuine blocker preventing meaningful work; provide an explicit reason. Ordinary candidate failures are not blockers.")
    def terminate_experiment(experiment_id: str, reason: str) -> dict[str, Any]:
        return sessions.terminate(experiment_id, reason)

    return server, sessions


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the stable FPG V3 MCP stdio server.")
    parser.add_argument("--recording-root", type=Path, default=_RECORDING_DEFAULT)
    # Transitional options for existing manager-generated configurations.
    parser.add_argument("--experiment-id")
    parser.add_argument("--requirements", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--target-quality-score", type=float, default=90)
    parser.add_argument("--max-duration-seconds", type=int, default=1200)
    parser.add_argument("--max-evaluations", type=int, default=30)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(stream=__import__("sys").stderr, level=logging.INFO)
    server, sessions = create_mcp_server(recording_root=args.recording_root, experiment_id=args.experiment_id,
        requirements_path=args.requirements, policy_path=args.policy, target_quality_score=args.target_quality_score,
        max_duration_seconds=args.max_duration_seconds, max_evaluations=args.max_evaluations)
    try:
        server.run(transport="stdio")
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        sessions.close(str(exc))
        _LOG.exception("V3 MCP server failed")
        return 1
    finally:
        sessions.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
