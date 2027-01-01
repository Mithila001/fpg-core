"""Local, bounded execution and durable records for V3 AI design experiments.

Each accepted full-evaluation submission consumes one evaluation, including a
malformed candidate. Successfully parsed geometry is retained even when the
canonical communication operation reports invalid/undetermined evaluation.
Identical geometry is stored once in ``candidate_geometry`` and referenced by
every evaluation entry, so repeated evaluations remain visible without copying
large geometry repeatedly. One atomic JSON document is rewritten after each
event; the small configured evaluation cap bounds this simple whole-record
rewrite strategy. Activity is also appended as JSONL for easy streaming.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, fields, is_dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .ai_communication.contracts import CommunicationError, OperationStatus, Response
from .evaluation.contracts import MAX_DOCUMENT_BYTES, ResourceLimitError, parse_candidate_json
from .evaluation.domain import Candidate, canonical_candidate, fingerprint

DEFAULT_RECORDING_ROOT = Path(__file__).resolve().parents[3] / "data" / "v3" / "mcp-experiments"


def recording_root() -> Path:
    """Return the shared V3 recording location, including the Lab override."""
    configured = os.environ.get("FPG_V3_MCP_RECORDING_ROOT")
    return Path(configured).expanduser() if configured else DEFAULT_RECORDING_ROOT
_MAX_ACTIVITY_BYTES = 1_000_000
_MAX_ACTIVITY_EVENTS = 1_000
_MAX_ASSISTANCE_CANDIDATES = 256


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, MappingProxyType):
        value = dict(value)
    if is_dataclass(value):
        return {field.name: _json_value(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"unsupported record value: {type(value).__name__}")


def _candidate_document(geometry: dict[str, Any]) -> str:
    """Project retained canonical geometry back to the public candidate schema."""
    def coordinate(value: Any) -> str:
        return str(Decimal(str(value)))

    def points_json(points: Any) -> str:
        return "[" + ",".join(
            "[" + coordinate(point["x"] if isinstance(point, dict) else point.x) + ","
            + coordinate(point["y"] if isinstance(point, dict) else point.y) + "]"
            for point in points
        ) + "]"

    rooms = []
    for room in geometry["rooms"]:
        polygon = room["polygon"]
        vertices = polygon["vertices"] if isinstance(polygon, dict) else polygon.vertices
        projected = {"id": room["id"], "type": str(room["type"]), "polygon": None}
        for field in ("attached_to", "name"):
            if room.get(field) is not None:
                projected[field] = room[field]
        serialized = json.dumps(projected, ensure_ascii=False, separators=(",", ":"))
        rooms.append(serialized.replace('"polygon":null', f'"polygon":{points_json(vertices)}'))
    openings = []
    for opening in geometry["openings"]:
        segment = opening["segment"]
        projected = {
            "id": opening["id"], "kind": str(opening["kind"]), "role": str(opening["role"]),
            "segment": None,
            "rooms": list(opening["rooms"]),
        }
        serialized = json.dumps(projected, ensure_ascii=False, separators=(",", ":"))
        openings.append(serialized.replace('"segment":null', f'"segment":{points_json(segment)}'))
    return '{"schema_version":1,"rooms":[' + ",".join(rooms) + '],"openings":[' + ",".join(openings) + "]}"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class ExperimentConfig:
    experiment_id: str
    requirements_path: Path
    policy_path: Path
    target_quality_score: float = 90
    max_duration_seconds: float = 1200
    max_evaluations: int = 30
    recording_root: Path = DEFAULT_RECORDING_ROOT

    def __post_init__(self) -> None:
        if (not isinstance(self.experiment_id, str) or not self.experiment_id
                or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in self.experiment_id)):
            raise ValueError("experiment_id must contain only letters, digits, hyphens, or underscores")
        if (isinstance(self.target_quality_score, bool)
                or not isinstance(self.target_quality_score, (int, float))
                or not math.isfinite(self.target_quality_score)
                or not 0 <= self.target_quality_score <= 100):
            raise ValueError("target_quality_score must be between 0 and 100")
        if (isinstance(self.max_duration_seconds, bool)
                or not isinstance(self.max_duration_seconds, (int, float))
                or not math.isfinite(self.max_duration_seconds)
                or self.max_duration_seconds <= 0):
            raise ValueError("max_duration_seconds must be positive")
        if type(self.max_evaluations) is not int or self.max_evaluations <= 0:
            raise ValueError("max_evaluations must be a positive integer")


class ExperimentSession:
    """Serialize capability calls and persist an experiment after each event."""

    _READ_ONLY_AFTER_BUDGET = frozenset({"get_evaluation_details"})

    def __init__(self, context: Any, config: ExperimentConfig, provenance: dict[str, Any],
                 evidence_provider: Callable[[str], dict[str, Any] | None] | None = None):
        self.context = context
        self.config = config
        self._lock = threading.RLock()
        self._started = time.monotonic()
        self._finished_elapsed: float | None = None
        self._evidence_provider = evidence_provider
        self._evaluations = 0
        self._target_achieved = False
        self._state = "active"
        self._exhaustion_reason: str | None = None
        self._root = Path(config.recording_root).expanduser().resolve()
        self._directory = self._root / config.experiment_id
        self._record_path = self._directory / "experiment.json"
        self._activity_path = self._directory / "activity.jsonl"
        self._record: dict[str, Any] = {
            "schema_version": 1,
            "experiment_id": config.experiment_id,
            "created_at": _utc_now(),
            "task_context_id": context.id,
            "trusted_configuration": _json_value(provenance),
            "trusted_task_snapshot": {
                "requirements": _json_value(context.requirements) if hasattr(context, "requirements") else None,
                "policy": _json_value(context.policy) if hasattr(context, "policy") else None,
                "context_id": context.id,
                "evaluator_version": getattr(context, "evaluator_version", None),
                "schema_version": getattr(context, "schema_version", None),
            },
            "execution_configuration": {
                "target_validity": "valid",
                "target_quality_score": config.target_quality_score,
                "target_metric": "raw_functional_score",
                "max_duration_seconds": config.max_duration_seconds,
                "max_evaluations": config.max_evaluations,
                "requirements_path": str(config.requirements_path),
                "policy_path": str(config.policy_path),
            },
            "status": "active",
            "target_achieved": False,
            "evaluations": [],
            "candidate_geometry": {},
            "best_candidate": None,
            "valid_candidate_count": 0,
            "valid_candidates_without_score": 0,
            "rejected_completion_count": 0,
            "termination_reason": None,
        }
        with self._lock:
            self._directory.mkdir(parents=True, exist_ok=False)
            self._persist()
            self._event("experiment_initialized", "ok")

    @classmethod
    def activate_prepared(
        cls, context: Any, config: ExperimentConfig, provenance: dict[str, Any],
        record: dict[str, Any], claim_path: Path,
        evidence_provider: Callable[[str], dict[str, Any] | None] | None = None,
    ) -> ExperimentSession:
        """Activate a validated prepared record while its exclusive claim is held."""
        if (claim_path.resolve().parent != (Path(config.recording_root).expanduser().resolve() / config.experiment_id)
                or not claim_path.is_file()):
            raise RuntimeError("exclusive execution ownership is required")
        if (record.get("experiment_id") != config.experiment_id or record.get("status") != "prepared"
                or record.get("task_context_id") != context.id):
            raise ValueError("prepared record does not match the validated task context")
        self = cls.__new__(cls)
        self.context = context
        self.config = config
        self._lock = threading.RLock()
        self._started = time.monotonic()
        self._finished_elapsed = None
        self._evidence_provider = evidence_provider
        self._evaluations = len(record.get("evaluations", []))
        self._target_achieved = bool(record.get("target_achieved", False))
        self._state = "active"
        self._exhaustion_reason = None
        self._root = Path(config.recording_root).expanduser().resolve()
        self._directory = self._root / config.experiment_id
        self._record_path = self._directory / "experiment.json"
        self._activity_path = self._directory / "activity.jsonl"
        self._record = dict(record)
        self._record["execution_started_at"] = _utc_now()
        self._record["rejected_completion_count"] = 0
        self._event("experiment_activated", "ok")
        return self

    def _elapsed(self) -> float:
        return self._finished_elapsed if self._finished_elapsed is not None else max(0.0, time.monotonic() - self._started)

    def _persist(self) -> None:
        self._record["status"] = self._state
        self._record["elapsed_seconds"] = round(self._elapsed(), 3)
        self._record["status_summary"] = self._status_data()
        self._record["elapsed_seconds"] = self._record["status_summary"]["elapsed_seconds"]
        temporary = self._record_path.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(self._record, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self._record_path)

    def _event(self, event: str, operation_status: str, *, capability: str | None = None,
               duration_seconds: float | None = None, detail: str | None = None) -> None:
        item: dict[str, Any] = {
            "timestamp": _utc_now(), "elapsed_seconds": round(self._elapsed(), 3),
            "event": event, "operation_status": operation_status,
        }
        if capability:
            item["capability"] = capability
        if duration_seconds is not None:
            item["duration_seconds"] = round(duration_seconds, 3)
        if detail:
            item["detail"] = detail[:500]
        self._append_activity(item)
        self._persist()

    def record_mcp_interaction(self, capability: str, duration: float, interaction: dict[str, Any],
                               totals: dict[str, Any]) -> None:
        """Persist compact lifetime totals independently of the bounded timeline."""
        with self._lock:
            path = self._directory / "mcp_interactions.json"
            temporary = path.with_suffix(".json.tmp")
            with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(totals, stream, separators=(",", ":"), allow_nan=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            self._append_activity({
                "timestamp": _utc_now(), "elapsed_seconds": round(self._elapsed(), 3),
                "event": "mcp_interaction", "experiment_id": self.config.experiment_id,
                "capability": capability, "duration_seconds": round(duration, 3), **interaction,
            })

    def _append_activity(self, item: dict[str, Any]) -> None:
        with self._activity_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        if self._activity_path.stat().st_size > _MAX_ACTIVITY_BYTES:
            lines = self._activity_path.read_text(encoding="utf-8").splitlines()[-_MAX_ACTIVITY_EVENTS:]
            temporary_activity = self._activity_path.with_suffix(".jsonl.tmp")
            with temporary_activity.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write("\n".join(lines) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_activity, self._activity_path)

    def _exhaust_if_needed(self) -> str | None:
        if self._state != "active":
            return self._exhaustion_reason
        if self._elapsed() >= self.config.max_duration_seconds:
            self._state = "budget_exhausted"
            self._exhaustion_reason = "time_budget_exhausted"
            self._record["termination_reason"] = self._exhaustion_reason
            self._record["finished_at"] = _utc_now()
            self._finished_elapsed = self._elapsed()
            self._event("execution_budget_exhausted", "time_budget_exhausted")
        elif self._evaluations >= self.config.max_evaluations:
            self._state = "budget_exhausted"
            self._exhaustion_reason = "evaluation_budget_exhausted"
            self._record["termination_reason"] = self._exhaustion_reason
            self._record["finished_at"] = _utc_now()
            self._finished_elapsed = self._elapsed()
            self._event("execution_budget_exhausted", "evaluation_budget_exhausted")
        return self._exhaustion_reason

    def _unavailable(self, capability: str, reason: str) -> Response[Any]:
        return Response(capability, self.context.id, OperationStatus.UNAVAILABLE,
                        limitations=(reason,), data={"execution_status": self._state,
                                                     "budget_reason": self._exhaustion_reason})

    def call(self, capability: str, operation: Callable[..., Response[Any]], *args: Any,
             **kwargs: Any) -> Response[Any]:
        with self._lock:
            started = time.monotonic()
            submitted_elapsed = round(self._elapsed(), 3)
            is_evaluation = capability == "evaluate_candidate"
            candidate_capabilities = {
                "evaluate_candidate", "analyze_partial_candidate",
                "get_opening_opportunities", "get_connectivity",
            }
            candidate_reference = kwargs.pop("candidate_reference", None)
            candidate_document = kwargs.get("candidate_document", args[0] if args else None)
            if capability in candidate_capabilities:
                if candidate_reference is not None and candidate_document is not None:
                    return Response(capability, self.context.id, OperationStatus.INVALID_INPUT,
                                    error=CommunicationError(
                                        "ambiguous_candidate", "Supply candidate_document or candidate_reference, not both.",
                                        ("candidate_document", "candidate_reference")))
                if candidate_reference is not None:
                    prefix = f"cand_{self.config.experiment_id}_"
                    if not isinstance(candidate_reference, str) or not candidate_reference.startswith(prefix):
                        return Response(capability, self.context.id, OperationStatus.INVALID_INPUT,
                                        error=CommunicationError(
                                            "invalid_candidate_reference", "Candidate reference is malformed or belongs to another experiment.",
                                            ("candidate_reference",)))
                    fingerprint_value = candidate_reference[len(prefix):]
                    if len(fingerprint_value) != 64 or any(
                        char not in "0123456789abcdef" for char in fingerprint_value
                    ):
                        return Response(capability, self.context.id, OperationStatus.INVALID_INPUT,
                                        error=CommunicationError(
                                            "invalid_candidate_reference", "Candidate reference fingerprint is malformed.",
                                            ("candidate_reference",)))
                    geometry = self._record["candidate_geometry"].get(fingerprint_value)
                    if geometry is None:
                        return Response(capability, self.context.id, OperationStatus.INVALID_INPUT,
                                        error=CommunicationError(
                                            "unknown_candidate_reference", "Candidate reference is not retained by this experiment.",
                                            ("candidate_reference",)))
                    candidate_document = _candidate_document(geometry)
                    if "candidate_document" in kwargs:
                        kwargs["candidate_document"] = candidate_document
                    else:
                        args = (candidate_document, *args[1:]) if args else (candidate_document,)
                elif candidate_document is None:
                    return Response(capability, self.context.id, OperationStatus.INVALID_INPUT,
                                    error=CommunicationError(
                                        "missing_candidate", "Supply candidate_document or candidate_reference.",
                                        ("candidate_document", "candidate_reference")))
            reason = self._exhaust_if_needed()
            if self._state == "active" and is_evaluation and self._evaluations >= self.config.max_evaluations:
                self._state = "budget_exhausted"
                self._exhaustion_reason = "evaluation_budget_exhausted"
                self._record["termination_reason"] = self._exhaustion_reason
                self._record["finished_at"] = _utc_now()
                self._finished_elapsed = self._elapsed()
                self._event("execution_budget_exhausted", "evaluation_budget_exhausted")
                reason = self._exhaustion_reason
            if self._state != "active" and capability not in self._READ_ONLY_AFTER_BUDGET:
                response = self._unavailable(capability, reason or f"Experiment is {self._state}.")
                self._event("capability_invoked", "unavailable", capability=capability)
                return response

            candidate: Candidate | None = None
            candidate_text: str | None = None
            parse_error: str | None = None
            submission_issue: str | None = None
            evaluation_record: dict[str, Any] | None = None
            retained_fingerprint: str | None = None
            reference_limitation: str | None = None
            if capability in candidate_capabilities:
                try:
                    candidate = parse_candidate_json(candidate_document)
                except Exception as exc:
                    candidate = None
                    if is_evaluation:
                        parse_error = str(exc)
                        submission_issue = "resource_limited" if isinstance(exc, ResourceLimitError) else "malformed"
                if candidate is not None:
                    canonical = canonical_candidate(candidate)
                    retained_fingerprint = fingerprint(canonical)
                    if not is_evaluation and (
                        retained_fingerprint in self._record["candidate_geometry"]
                        or len(self._record["candidate_geometry"]) < _MAX_ASSISTANCE_CANDIDATES
                    ):
                        self._record["candidate_geometry"].setdefault(retained_fingerprint, _json_value(canonical))
                    elif not is_evaluation:
                        retained_fingerprint = None
                        reference_limitation = (
                            "The experiment candidate reference limit was reached. This assistance result is "
                            "available, but the new geometry was not retained for later reference-based calls."
                        )
            if is_evaluation:
                self._evaluations += 1
                candidate_text = kwargs.get("candidate_document", args[0] if args else None)
                evaluation_record = self._start_evaluation_record(
                    candidate, parse_error, candidate_text, submitted_elapsed
                )
                self._event("candidate_evaluation_started", "started", capability=capability)
            else:
                self._event("capability_invoked", "started", capability=capability)

            try:
                response = operation(self.context, *args, **kwargs)
            except Exception as exc:
                duration = time.monotonic() - started
                if is_evaluation:
                    assert evaluation_record is not None
                    self._record_malformed_or_rejected(evaluation_record, None, "failed",
                                                       str(exc), duration)
                    self._event("candidate_evaluation_failed", "failed", capability=capability,
                                duration_seconds=duration, detail=str(exc))
                    self._exhaust_if_needed()
                else:
                    self._event("capability_invoked", "failed", capability=capability,
                                duration_seconds=duration, detail=str(exc))
                raise

            duration = time.monotonic() - started
            if capability in candidate_capabilities:
                if retained_fingerprint is None and candidate_reference is not None:
                    retained_fingerprint = candidate_reference[len(f"cand_{self.config.experiment_id}_"):]
                if retained_fingerprint is not None and candidate_reference is None:
                    geometry = self._record["candidate_geometry"][retained_fingerprint]
                    if len(_candidate_document(geometry).encode("utf-8")) > MAX_DOCUMENT_BYTES:
                        retained_fingerprint = None
                        reference_limitation = "The canonical candidate document exceeds the reference size limit."
                if retained_fingerprint is not None or reference_limitation is not None:
                    data = response.data
                    if retained_fingerprint is not None:
                        data = dict(data) if isinstance(data, dict) else {}
                        data["candidate_fingerprint"] = retained_fingerprint
                        data["candidate_reference"] = f"cand_{self.config.experiment_id}_{retained_fingerprint}"
                    limitations = response.limitations
                    if reference_limitation is not None:
                        limitations = (*limitations, reference_limitation)
                    response = Response(response.capability, response.context_id, response.status,
                                        data=data, limitations=limitations,
                                        error=response.error, schema_version=response.schema_version)
            if is_evaluation:
                assert evaluation_record is not None
                data = response.data if isinstance(response.data, dict) else {}
                canonical_fingerprint = (data.get("provenance") or {}).get("candidate_fingerprint")
                if candidate is not None and isinstance(canonical_fingerprint, str):
                    geometry = _json_value(canonical_candidate(candidate))
                    self._record["candidate_geometry"].setdefault(canonical_fingerprint, geometry)
                    evaluation_record["candidate_fingerprint"] = canonical_fingerprint
                    evaluation_record["candidate_geometry_ref"] = canonical_fingerprint
                self._record_malformed_or_rejected(
                    evaluation_record, response,
                    (submission_issue if submission_issue else
                     "resource_limited" if response.status is OperationStatus.RESOURCE_LIMIT else
                     "rejected" if response.status is OperationStatus.INVALID_INPUT
                     else "failed" if response.status is OperationStatus.INTERNAL_ERROR
                     else "completed" if candidate else "malformed"),
                    parse_error, duration,
                )
                evaluation_id = (data.get("evaluation_id") if isinstance(data, dict) else None)
                if evaluation_id and self._evidence_provider is not None:
                    try:
                        evidence = self._evidence_provider(evaluation_id)
                        if evidence is not None:
                            evidence_path = self._directory / "evaluation_evidence" / f"{evaluation_id}.json"
                            evidence_path.parent.mkdir(parents=True, exist_ok=True)
                            temporary = evidence_path.with_suffix(".json.tmp")
                            with temporary.open("w", encoding="utf-8", newline="\n") as stream:
                                json.dump(_json_value(evidence), stream, ensure_ascii=False, indent=2, allow_nan=False)
                                stream.write("\n")
                                stream.flush()
                                os.fsync(stream.fileno())
                            os.replace(temporary, evidence_path)
                            evaluation_record["detailed_evidence_ref"] = str(evidence_path.relative_to(self._directory))
                        else:
                            evaluation_record["detailed_evidence_unavailable"] = True
                    except (OSError, TypeError, ValueError):
                        evaluation_record["detailed_evidence_unavailable"] = True
                if evaluation_id and "detailed_evidence_ref" not in evaluation_record:
                    evaluation_record["detailed_evidence_unavailable"] = True
                previous_best = self._record["best_candidate"]
                previous_target = self._target_achieved
                if evaluation_record["outcome"] == "completed" and response.status is OperationStatus.OK:
                    self._update_best(response, len(self._record["evaluations"]))
                if self._target_achieved and not previous_target:
                    self._record["target_achieved_elapsed_seconds"] = evaluation_record["elapsed_seconds"]
                if self._record["best_candidate"] != previous_best:
                    self._event("new_best_valid_candidate", "ok")
                if self._target_achieved and not previous_target:
                    self._event("target_achieved", "ok")
                event = ("candidate_evaluation_failed"
                         if response.status in {OperationStatus.INVALID_INPUT, OperationStatus.RESOURCE_LIMIT,
                                                OperationStatus.INTERNAL_ERROR}
                         else "candidate_evaluation_completed")
                self._event(event, response.status.value, capability=capability,
                            duration_seconds=duration)
                self._exhaust_if_needed()
            else:
                self._event("capability_invoked", response.status.value,
                            capability=capability, duration_seconds=duration)
            return response

    def _start_evaluation_record(self, candidate: Candidate | None,
                                 parse_error: str | None, candidate_text: str | None,
                                 submitted_elapsed: float | None = None) -> dict[str, Any]:
        elapsed = round(self._elapsed(), 3)
        item: dict[str, Any] = {
            "evaluation_sequence": self._evaluations,
            "submitted_at": _utc_now(),
            "elapsed_seconds": elapsed,
            "submitted_elapsed_seconds": elapsed if submitted_elapsed is None else submitted_elapsed,
            "outcome": "pending",
        }
        if candidate is not None:
            item["submitted_candidate_fingerprint"] = fingerprint(candidate)
            candidate = canonical_candidate(candidate)
            candidate_fingerprint = fingerprint(candidate)
            self._record["candidate_geometry"].setdefault(candidate_fingerprint, _json_value(candidate))
            item["candidate_fingerprint"] = candidate_fingerprint
            item["candidate_geometry_ref"] = candidate_fingerprint
        if parse_error:
            item["parse_error"] = parse_error
        if isinstance(candidate_text, str):
            item["submitted_document_fingerprint"] = hashlib.sha256(candidate_text.encode("utf-8", errors="surrogatepass")).hexdigest()
        item["candidate_fingerprint"] = fingerprint(candidate) if candidate is not None else None
        if candidate is not None:
            item["candidate_geometry_ref"] = item["candidate_fingerprint"]
        self._record["evaluations"].append(item)
        self._persist()
        return item

    def _record_malformed_or_rejected(self, item: dict[str, Any], response: Response[Any] | None,
                                      outcome: str, detail: str | None = None,
                                      duration: float | None = None) -> None:
        item["outcome"] = outcome
        item["completed_at"] = _utc_now()
        item["elapsed_seconds"] = round(self._elapsed(), 3)
        if duration is not None:
            item["duration_seconds"] = round(duration, 3)
        if response is not None:
            item["response"] = response.to_dict()
            data = response.data or {}
            item["evaluation_id"] = data.get("evaluation_id") if isinstance(data, dict) else None
            item["validity"] = data.get("validity") if isinstance(data, dict) else None
            item["acceptance_status"] = data.get("acceptance_status") if isinstance(data, dict) else None
            item["evaluation"] = data.get("evaluation") if isinstance(data, dict) else None
            quality = data.get("quality", {}) if isinstance(data, dict) else {}
            item["quality_score"] = quality.get("score")
            item["quality_score_available"] = quality.get("score_availability") == "available"
            item["evaluation_provenance"] = data.get("provenance") if isinstance(data, dict) else None
        else:
            item["error"] = detail or "Evaluation operation failed."
        if "candidate_fingerprint" not in item and detail:
            item["parse_error"] = detail
    def _update_best(self, response: Response[Any], sequence: int) -> None:
        data = response.data or {}
        if not isinstance(data, dict):
            return
        validity = data.get("validity")
        evaluation = data.get("evaluation") or {}
        score = evaluation.get("raw_functional_score") if isinstance(evaluation, dict) else None
        final_score = evaluation.get("final_score") if isinstance(evaluation, dict) else None
        if validity != "valid":
            return
        self._record["valid_candidate_count"] += 1
        if not (isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score)):
            self._record["valid_candidates_without_score"] += 1
        if data.get("acceptance_status") != "accepted":
            return
        if isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score):
            if score >= self.config.target_quality_score:
                self._target_achieved = True
                self._record["target_achieved"] = True
        current = self._record["best_candidate"]
        has_final_score = (isinstance(final_score, (int, float)) and
                           not isinstance(final_score, bool) and math.isfinite(final_score))
        current_final_score = current.get("final_score") if current else None
        if (current is None or
                (has_final_score and (current_final_score is None or final_score > current_final_score))):
            self._record["best_candidate"] = {
                "evaluation_sequence": sequence,
                "evaluation_id": data.get("evaluation_id"),
                "candidate_fingerprint": self._record["evaluations"][-1].get("candidate_fingerprint"),
                "quality_score": score,
                "final_score": final_score if has_final_score else None,
                "acceptance_status": data["acceptance_status"],
                "evaluation": evaluation,
            }

    def _status_data(self) -> dict[str, Any]:
        elapsed = self._elapsed()
        best = self._record["best_candidate"]
        remaining_time = max(0.0, self.config.max_duration_seconds - elapsed)
        remaining_evaluations = max(0, self.config.max_evaluations - self._evaluations)
        return {
            "experiment_id": self.config.experiment_id,
            "status": self._state,
            "elapsed_seconds": round(elapsed, 3),
            "remaining_time_seconds": round(remaining_time, 3),
            "evaluation_count": self._evaluations,
            "remaining_evaluations": remaining_evaluations,
            "further_exploration_permitted": self._state == "active" and remaining_time > 0 and remaining_evaluations > 0,
            "best_valid_score": best["quality_score"] if best else None,
            "best_functional_score": best.get("quality_score") if best else None,
            "best_accepted_score": best.get("quality_score") if best else None,
            "best_accepted_candidate_available": best is not None,
            "best_final_score": best.get("final_score") if best else None,
            "valid_candidate_count": self._record["valid_candidate_count"],
            "valid_candidates_without_score": self._record["valid_candidates_without_score"],
            "target_quality_score": self.config.target_quality_score,
            "target_metric": "raw_functional_score",
            "target_achieved": self._target_achieved,
            "completion_eligible": self._state == "active" and self._target_achieved,
            "budget_reason": self._exhaustion_reason,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            self._exhaust_if_needed()
            status = self._status_data()
            self._persist()
            return status

    def complete(self, note: str | None = None) -> dict[str, Any]:
        """Complete only after the authoritative accepted-candidate target is met."""
        with self._lock:
            self._exhaust_if_needed()
            if self._state != "active":
                reason = "already_terminated"
            elif not self._target_achieved:
                reason = "target_not_achieved"
            else:
                self._terminal("completed", "experiment_completed", note)
                if self._state == "completed":
                    return {"completion_accepted": True, "completion_reason": "target_achieved",
                            **self._status_data()}
                reason = "already_terminated"
            self._record["rejected_completion_count"] += 1
            self._event("completion_rejected", reason,
                        detail=self._state if reason == "already_terminated" else None)
            return {"completion_accepted": False, "completion_reason": reason,
                    **self._status_data()}

    def interrupt(self) -> None:
        self._terminal("interrupted", "experiment_interrupted")

    def terminate(self, reason: str) -> None:
        """Record an explicit unsuccessful stop when execution is genuinely blocked."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("termination reason must be a non-empty string")
        self._terminal("interrupted", "experiment_interrupted", reason.strip())

    def fail(self, error: str) -> None:
        self._terminal("failed", "experiment_failed", error)

    def _terminal(self, state: str, event: str, detail: str | None = None) -> None:
        with self._lock:
            if self._state in {"completed", "interrupted", "failed", "budget_exhausted"}:
                return
            for item in self._record["evaluations"]:
                if item["outcome"] == "pending":
                    self._record_malformed_or_rejected(item, None, "failed", detail or "Experiment ended before evaluation completed.")
            self._exhaust_if_needed()
            if self._state in {"completed", "interrupted", "failed", "budget_exhausted"}:
                return
            self._state = state
            self._record["finished_at"] = _utc_now()
            self._record["termination_reason"] = state
            self._finished_elapsed = max(0.0, time.monotonic() - self._started)
            if detail:
                field = "completion_note" if state == "completed" else (
                    "termination_detail" if state == "interrupted" else "failure_detail")
                self._record[field] = detail[:1000]
            for item in self._record["evaluations"]:
                if item["outcome"] == "pending":
                    item["outcome"] = state
                    item["error"] = detail or f"Experiment ended while evaluation {item['evaluation_sequence']} was running."
                    item["elapsed_seconds"] = round(self._elapsed(), 3)
            self._event(event, "ok", detail=detail)

    def close(self) -> None:
        self.interrupt()

    def __enter__(self) -> ExperimentSession:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if exc is not None:
            self.fail(str(exc))
        else:
            self.close()
