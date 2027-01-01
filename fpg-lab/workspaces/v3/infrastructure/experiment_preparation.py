"""Filesystem-backed preparation of trusted V3 AI experiments."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from infrastructure.ai_communication import TaskContext, create_task_context
from infrastructure.evaluation import (
    load_policy_toml,
    parse_requirements_json,
    parse_requirements_toml,
)
from infrastructure.experiment_runtime import ExperimentConfig, _json_value, _utc_now

_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class PreparedExperiment:
    config: ExperimentConfig
    context: TaskContext
    provenance: dict[str, Any]
    record: dict[str, Any]


def _trusted_context(requirements_path: Path, policy_path: Path) -> tuple[TaskContext, dict[str, Any], str, str]:
    requirements_text = requirements_path.read_text(encoding="utf-8")
    if requirements_path.suffix.lower() == ".json":
        requirements = parse_requirements_json(requirements_text)
    elif requirements_path.suffix.lower() == ".toml":
        requirements = parse_requirements_toml(requirements_text)
    else:
        raise ValueError("requirements file must use .json or .toml")
    policy_text = policy_path.read_text(encoding="utf-8")
    policy = load_policy_toml(policy_text)
    context = create_task_context(requirements, policy)
    provenance = {
        "requirements_source": str(requirements_path.resolve()),
        "requirements_format": requirements_path.suffix.lower().lstrip("."),
        "requirements_sha256": hashlib.sha256(requirements_text.encode("utf-8")).hexdigest(),
        "policy_source": str(policy_path.resolve()),
        "policy_sha256": hashlib.sha256(policy_text.encode("utf-8")).hexdigest(),
        "policy_profile_id": policy.profile_id,
        "policy_fingerprint": policy.fingerprint,
        "context_id": context.id,
        "evaluator_version": context.evaluator_version,
        "schema_version": context.schema_version,
    }
    return context, provenance, requirements_text, policy_text


def _write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def prepare_experiment(config: ExperimentConfig) -> dict[str, Any]:
    """Validate trusted inputs and reserve an ID with a durable prepared record."""
    if not isinstance(config, ExperimentConfig):
        raise TypeError("config must be an ExperimentConfig")
    context, provenance, requirements_text, policy_text = _trusted_context(
        Path(config.requirements_path), Path(config.policy_path)
    )
    root = Path(config.recording_root).expanduser().resolve()
    directory = root / config.experiment_id
    directory.mkdir(parents=True, exist_ok=False)
    try:
        requirements_name = "requirements." + provenance["requirements_format"]
        snapshots = directory / "trusted_inputs"
        snapshots.mkdir()
        (snapshots / requirements_name).write_text(requirements_text, encoding="utf-8", newline="\n")
        (snapshots / "policy.toml").write_text(policy_text, encoding="utf-8", newline="\n")
        record = {
            "schema_version": _SCHEMA_VERSION,
            "experiment_id": config.experiment_id,
            "created_at": _utc_now(),
            "prepared_at": _utc_now(),
            "experiment_type": "external_ai",
            "task_context_id": context.id,
            "trusted_configuration": {**provenance, "requirements_snapshot": f"trusted_inputs/{requirements_name}",
                                      "policy_snapshot": "trusted_inputs/policy.toml"},
            "trusted_task_snapshot": {
                "requirements": _json_value(context.requirements), "policy": _json_value(context.policy),
                "context_id": context.id, "evaluator_version": context.evaluator_version,
                "schema_version": context.schema_version,
            },
            "execution_configuration": {
                "target_validity": "valid", "target_quality_score": config.target_quality_score,
                "target_metric": "raw_functional_score",
                "max_duration_seconds": config.max_duration_seconds, "max_evaluations": config.max_evaluations,
                "requirements_path": str(config.requirements_path), "policy_path": str(config.policy_path),
            },
            "status": "prepared", "elapsed_seconds": 0.0, "target_achieved": False,
            "evaluations": [], "candidate_geometry": {}, "best_candidate": None,
            "valid_candidate_count": 0, "valid_candidates_without_score": 0,
            "termination_reason": None,
            "status_summary": {
                "experiment_id": config.experiment_id, "status": "prepared", "elapsed_seconds": 0.0,
                "remaining_time_seconds": config.max_duration_seconds, "evaluation_count": 0,
                "remaining_evaluations": config.max_evaluations, "best_valid_score": None,
                "valid_candidate_count": 0, "valid_candidates_without_score": 0,
                "target_quality_score": config.target_quality_score, "target_metric": "raw_functional_score",
                "best_functional_score": None, "best_final_score": None, "target_achieved": False,
                "budget_reason": None,
            },
        }
        _write_json(directory / "experiment.json", record)
        return record
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def load_prepared_experiment(experiment_id: str, recording_root: Path | None = None) -> PreparedExperiment:
    """Load and revalidate a prepared record and its immutable input snapshots."""
    # Reuse ExperimentConfig's experiment ID validation without trusting record values.
    root = Path(recording_root if recording_root is not None else ExperimentConfig.__dataclass_fields__["recording_root"].default).expanduser().resolve()
    config = ExperimentConfig(experiment_id, Path(""), Path(""), recording_root=root)
    directory = root / experiment_id
    record_path = directory / "experiment.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("prepared experiment record must be a JSON object")
    if record.get("experiment_id") != experiment_id or record.get("schema_version") != _SCHEMA_VERSION:
        raise ValueError("prepared experiment record identity or schema is invalid")
    if record.get("status") != "prepared":
        raise ValueError(f"experiment is {record.get('status')}, not prepared")
    if (record.get("elapsed_seconds") != 0 or record.get("evaluations") != []
            or record.get("candidate_geometry") != {} or record.get("best_candidate") is not None):
        raise ValueError("prepared experiment execution state is inconsistent")
    execution = record.get("execution_configuration")
    trusted = record.get("trusted_configuration")
    if not isinstance(execution, dict) or not isinstance(trusted, dict):
        raise ValueError("prepared experiment configuration is incomplete")
    requirements_path = directory / trusted.get("requirements_snapshot", "")
    policy_path = directory / trusted.get("policy_snapshot", "")
    snapshots = (directory / "trusted_inputs").resolve()
    requirements_path, policy_path = requirements_path.resolve(), policy_path.resolve()
    if requirements_path.parent != snapshots or policy_path.parent != snapshots:
        raise ValueError("prepared snapshot path is invalid")
    context, provenance, requirements_text, policy_text = _trusted_context(requirements_path, policy_path)
    snapshot = record.get("trusted_task_snapshot")
    if not isinstance(snapshot, dict):
        raise ValueError("prepared trusted task snapshot is missing")
    expected_snapshot = {
        "requirements": _json_value(context.requirements), "policy": _json_value(context.policy),
        "context_id": context.id, "evaluator_version": context.evaluator_version,
        "schema_version": context.schema_version,
    }
    if (hashlib.sha256(requirements_text.encode("utf-8")).hexdigest() != trusted.get("requirements_sha256")
            or hashlib.sha256(policy_text.encode("utf-8")).hexdigest() != trusted.get("policy_sha256")
            or context.id != record.get("task_context_id")
            or context.id != trusted.get("context_id")
            or snapshot != expected_snapshot):
        raise ValueError("prepared trusted input integrity or context identity check failed")
    config = ExperimentConfig(
        experiment_id, requirements_path, policy_path, execution["target_quality_score"],
        execution["max_duration_seconds"], execution["max_evaluations"], root,
    )
    return PreparedExperiment(config, context, provenance, record)
