"""Read-only access to durable V3 MCP experiment records."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from infrastructure.experiment_runtime import DEFAULT_RECORDING_ROOT as _DEFAULT_RECORDING_ROOT
from infrastructure.experiment_runtime import recording_root as default_recording_root

from .evaluation.domain import (
    Candidate,
    Opening,
    OpeningKind,
    OpeningRole,
    Point2,
    Polygon2,
    Requirements,
    Room,
    RoomRequirement,
    RoomType,
)

DEFAULT_RECORDING_ROOT = _DEFAULT_RECORDING_ROOT


def _document(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _valid_id(value: Any) -> bool:
    return (isinstance(value, str) and bool(value) and value not in {".", ".."}
            and "\x00" not in value and "/" not in value and "\\" not in value
            and Path(value).name == value)


class ExperimentHistory:
    """Inspect experiment snapshots without importing or starting the MCP SDK."""

    def __init__(self, recording_root: Path | None = None):
        self.root = Path(recording_root if recording_root is not None else default_recording_root()).expanduser()

    def list_experiments(self) -> list[dict[str, Any]]:
        try:
            records = []
            for path in self.root.glob("*/experiment.json"):
                record = _document(path)
                if record is None or not _valid_id(record.get("experiment_id")) or record["experiment_id"] != path.parent.name:
                    continue
                records.append(self._normalize(record))
        except OSError:
            return []
        return sorted(records, key=lambda item: str(item.get("created_at", "")), reverse=True)

    def load(self, experiment_id: str) -> dict[str, Any] | None:
        if not _valid_id(experiment_id):
            return None
        record = _document(self.root / experiment_id / "experiment.json")
        return self._normalize(record) if record is not None and record.get("experiment_id") == experiment_id else None

    @staticmethod
    def _normalize(record: dict[str, Any]) -> dict[str, Any]:
        result = dict(record)
        limitations = ([value for value in result["reader_limitations"] if isinstance(value, str)]
                       if isinstance(result.get("reader_limitations"), list) else [])
        if result.get("schema_version") != 1:
            limitations.append("Unsupported or missing experiment record schema.")
        if not isinstance(result.get("trusted_task_snapshot"), dict):
            limitations.append("Trusted requirements and policy snapshot is unavailable (legacy record).")
            result["trusted_task_snapshot"] = {}
        if not isinstance(result.get("status_summary"), dict):
            result["status_summary"] = {}
        if not isinstance(result.get("execution_configuration"), dict):
            result["execution_configuration"] = {}
        if not isinstance(result.get("candidate_geometry"), dict):
            result["candidate_geometry"] = {}
        if not isinstance(result.get("evaluations"), list):
            result["evaluations"] = []
        if not isinstance(result.get("best_candidate"), dict):
            result["best_candidate"] = None
        result["reader_limitations"] = list(dict.fromkeys(limitations))
        return result

    def evaluations(self, experiment_id: str, *, record: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        record = record if record is not None else self.load(experiment_id) or {}
        items = record.get("evaluations", [])
        return sorted((item for item in items if isinstance(item, dict)
                       and type(item.get("evaluation_sequence")) is int and item["evaluation_sequence"] > 0),
                      key=lambda item: item["evaluation_sequence"]) if isinstance(items, list) else []

    def candidate(self, experiment_id: str, evaluation: dict[str, Any], *, record: dict[str, Any] | None = None) -> Candidate | None:
        record = record if record is not None else self.load(experiment_id) or {}
        if not isinstance(evaluation, dict):
            return None
        ref = evaluation.get("candidate_geometry_ref") or evaluation.get("candidate_fingerprint")
        if not isinstance(ref, str) or not ref:
            return None
        data = record.get("candidate_geometry", {}).get(ref) if isinstance(record.get("candidate_geometry"), dict) else None
        if not isinstance(data, dict):
            return None
        try:
            rooms = tuple(Room(
                id=item["id"], type=RoomType(item["type"]),
                polygon=Polygon2(tuple(Point2(_number(p["x"]), _number(p["y"]))
                                        for p in item["polygon"]["vertices"])),
                attached_to=item.get("attached_to"), name=item.get("name"),
            ) for item in data["rooms"])
            openings = tuple(Opening(
                id=item["id"], kind=OpeningKind(item["kind"]), role=OpeningRole(item["role"]),
                segment=tuple(Point2(_number(p["x"]), _number(p["y"])) for p in item["segment"]),
                rooms=tuple(item["rooms"]),
            ) for item in data["openings"])
            if (any(not isinstance(room.id, str) or not room.id or len(room.polygon.vertices) < 3 for room in rooms)
                    or any(not isinstance(opening.id, str) or not opening.id or len(opening.segment) != 2
                           or any(not isinstance(room, str) for room in opening.rooms) for opening in openings)):
                return None
            return Candidate(rooms, openings)
        except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
            return None

    def requirements(self, experiment_id: str, *, record: dict[str, Any] | None = None) -> Requirements | None:
        record = record if record is not None else self.load(experiment_id) or {}
        snapshot = record.get("trusted_task_snapshot")
        data = snapshot.get("requirements") if isinstance(snapshot, dict) else None
        if not isinstance(data, dict):
            return None
        try:
            if data.get("front") not in {"north", "south", "east", "west"}:
                return None
            polygon = Polygon2(tuple(Point2(_number(p["x"]), _number(p["y"]))
                                     for p in data["buildable"]["vertices"]))
            if len(polygon.vertices) < 3:
                return None
            rooms = tuple(RoomRequirement(item["id"], RoomType(item["type"]), item["size"], item.get("attached_to"))
                          for item in data["rooms"])
            return Requirements(polygon, data["front"], data["size"], rooms,
                                _number(data["max_occupied_area"]) if data.get("max_occupied_area") is not None else None,
                                tuple(tuple(item) for item in data.get("required_openings", [])))
        except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
            return None

    def evidence(self, experiment_id: str, evaluation: dict[str, Any]) -> dict[str, Any] | None:
        if not _valid_id(experiment_id) or not isinstance(evaluation, dict):
            return None
        ref = evaluation.get("detailed_evidence_ref")
        if not isinstance(ref, str):
            return None
        try:
            directory = (self.root / experiment_id).resolve()
            path = (directory / ref).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if directory not in path.parents:
            return None
        return _document(path)

    def activity(self, experiment_id: str, limit: int = 30) -> list[dict[str, Any]]:
        if limit <= 0 or not _valid_id(experiment_id):
            return []
        path = self.root / experiment_id / "activity.jsonl"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
        except (OSError, UnicodeError):
            return []
        items = []
        for line in lines:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                items.append(item)
        return items

    def observability_summary(self, experiment_id: str, *, record: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Summarize durable exploration and optional MCP interaction history.

        Missing interaction sidecars stay unavailable for historical records.
        Evaluation-derived values only use fields that identify their meaning.
        """
        record = record if record is not None else self.load(experiment_id)
        if record is None:
            return None
        config = record.get("execution_configuration")
        config = config if isinstance(config, dict) else {}
        status_summary = record.get("status_summary")
        status_summary = status_summary if isinstance(status_summary, dict) else {}
        target_metric = status_summary.get("target_metric") or config.get("target_metric") or record.get("target_metric")
        target_score = status_summary.get("target_quality_score", config.get("target_quality_score"))
        evaluations = self.evaluations(experiment_id, record=record)
        fingerprints = [item.get("candidate_fingerprint") for item in evaluations
                        if isinstance(item.get("candidate_fingerprint"), str)]
        distinct = len(set(fingerprints))
        first_valid = None
        for item in evaluations:
            if not item.get("completed_at"):
                continue
            stages = item.get("evaluation")
            foundation = stages.get("foundational") if isinstance(stages, dict) else None
            if ((isinstance(foundation, dict) and foundation.get("status") == "pass")
                    or item.get("validity") == "valid"):
                first_valid = item.get("elapsed_seconds")
                break
        first_accepted = next((item.get("elapsed_seconds") for item in evaluations
                               if item.get("acceptance_status") == "accepted" and item.get("completed_at")), None)
        target_time = record.get("target_achieved_elapsed_seconds")
        if target_time is None and record.get("target_achieved") is True:
            if (target_metric == "raw_functional_score" and isinstance(target_score, (int, float))
                    and not isinstance(target_score, bool)):
                target_time = next((item.get("elapsed_seconds") for item in evaluations
                                    if item.get("acceptance_status") == "accepted"
                                    and item.get("completed_at")
                                    and isinstance(item.get("quality_score"), (int, float))
                                    and not isinstance(item.get("quality_score"), bool)
                                    and item["quality_score"] >= target_score), None)
        submitted_times = [item.get("submitted_elapsed_seconds") for item in evaluations]
        intervals = [round(right - left, 3) for left, right in zip(submitted_times, submitted_times[1:])
                     if isinstance(left, (int, float)) and not isinstance(left, bool)
                     and isinstance(right, (int, float)) and not isinstance(right, bool) and right >= left]
        interactions = None
        if _valid_id(experiment_id):
            interactions = _document(self.root / experiment_id / "mcp_interactions.json")
        interaction_summary = None
        if isinstance(interactions, dict):
            interaction_summary = {
                key: interactions.get(key) for key in (
                    "total", "by_capability", "by_outcome", "request_bytes", "response_bytes",
                    "direct_candidate_requests", "reference_candidate_requests", "repeated_requests",
                    "repetition_complete", "rejected_completions", "successful", "rejected", "errors", "unavailable",
                )
            }
        best_candidate = record.get("best_candidate")
        best_candidate = best_candidate if isinstance(best_candidate, dict) else {}
        accepted = status_summary.get("best_accepted_candidate_available")
        if not isinstance(accepted, bool):
            accepted = True if best_candidate.get("acceptance_status") == "accepted" else None
        return {
            "objective": {
                "target_metric": target_metric,
                "target_quality_score": target_score,
                "architecturally_accepted": accepted,
                "target_achieved": record.get("target_achieved"),
                "best_accepted_score": best_candidate.get("final_score"),
                "best_raw_functional_score": best_candidate.get("quality_score"),
                "termination_reason": record.get("termination_reason"),
                "termination_detail": record.get("termination_detail") or record.get("failure_detail"),
                "execution_state": record.get("status"),
                "elapsed_seconds": record.get("elapsed_seconds"),
                "rejected_completion_count": record.get("rejected_completion_count"),
                "max_evaluations": config.get("max_evaluations"),
                "max_duration_seconds": config.get("max_duration_seconds"),
                "remaining_evaluations": status_summary.get("remaining_evaluations"),
                "remaining_time_seconds": status_summary.get("remaining_time_seconds"),
            },
            "exploration": {
                "evaluations_consumed": len(evaluations),
                "distinct_candidates": distinct,
                "repeated_candidate_evaluations": max(0, len(fingerprints) - distinct),
                "first_valid_elapsed_seconds": first_valid,
                "first_accepted_elapsed_seconds": first_accepted,
                "target_achieved_elapsed_seconds": target_time,
                "submitted_elapsed_seconds_available": bool(submitted_times) and all(
                    isinstance(value, (int, float)) and not isinstance(value, bool) for value in submitted_times),
                "evaluation_intervals_seconds": intervals,
                "best_accepted_progression": quality_progression(evaluations)["best_final"],
            },
            "interactions": interaction_summary,
        }


def quality_progression(evaluations: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Return functional observations and accepted best-by-final progression without inventing history."""
    sequences, scores, best, finals, best_finals = [], [], [], [], []
    current = current_final = None
    for item in evaluations:
        sequences.append(item.get("evaluation_sequence"))
        raw_score = item.get("quality_score")
        score = (raw_score if item.get("quality_score_available") and item.get("validity") == "valid"
                 and isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool)
                 and 0 <= raw_score <= 100 and math.isfinite(raw_score) else None)
        scores.append(score)
        evaluation = item.get("evaluation")
        final = evaluation.get("final_score") if isinstance(evaluation, dict) else None
        if (not isinstance(final, (int, float)) or isinstance(final, bool)
                or not math.isfinite(final) or not 0 <= final <= 100):
            final = None
        finals.append(final)
        if item.get("acceptance_status") == "accepted" and final is not None:
            if current_final is None or final > current_final:
                current, current_final = score, final
        best.append(current)
        best_finals.append(current_final)
    return {"sequence": sequences, "score": scores, "best": best,
            "final_score": finals, "best_final": best_finals}


def _number(value: Any):
    from decimal import Decimal
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("record geometry contains a non-finite number")
    return number
