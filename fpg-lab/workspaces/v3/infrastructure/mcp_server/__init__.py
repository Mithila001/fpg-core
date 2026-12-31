"""stdio MCP adapter for trusted V3 AI communication experiments."""

from __future__ import annotations

import argparse
import logging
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
from infrastructure.experiment_runtime import ExperimentConfig, ExperimentSession

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - depends on optional extra
    raise ImportError(
        "The V3 MCP server requires the optional MCP SDK. Install it with "
        "`python -m pip install 'fpg-lab[mcp]'`."
    ) from exc

_LOG = logging.getLogger(__name__)
_DEFAULTS = Path(__file__).resolve().parents[2] / "experiments" / "t_series" / "t04a"
_RECORDING_DEFAULT = Path(__file__).resolve().parents[4] / "data" / "v3" / "mcp-experiments"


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
    provenance = {
        "requirements_source": str(requirements_path.resolve()),
        "requirements_format": requirements_path.suffix.lower().lstrip("."),
        "policy_source": str(policy_path.resolve()),
        "policy_profile_id": policy.profile_id,
        "policy_fingerprint": policy.fingerprint,
        "context_id": context.id,
        "evaluator_version": context.evaluator_version,
        "schema_version": context.schema_version,
    }
    return context, provenance


def create_mcp_server(
    *,
    experiment_id: str,
    requirements_path: Path,
    policy_path: Path,
    target_quality_score: float = 90,
    max_duration_seconds: int = 1200,
    max_evaluations: int = 30,
    recording_root: Path | None = None,
) -> tuple[FastMCP, ExperimentSession]:
    """Build the configured MCP server and its one immutable experiment session."""
    requirements_path = Path(requirements_path)
    policy_path = Path(policy_path)
    context, provenance = _load_trusted_context(requirements_path, policy_path)
    config = ExperimentConfig(
        experiment_id=experiment_id,
        requirements_path=requirements_path,
        policy_path=policy_path,
        target_quality_score=target_quality_score,
        max_duration_seconds=max_duration_seconds,
        max_evaluations=max_evaluations,
        recording_root=recording_root or _RECORDING_DEFAULT,
    )
    session = ExperimentSession(
        context, config, provenance,
        evidence_provider=lambda evaluation_id: detailed_evaluation_record(context, evaluation_id),
    )
    server = FastMCP(f"FPG V3 experiment {experiment_id}")

    def invoke(name: str, operation, *args, **kwargs) -> dict[str, Any]:
        response = session.call(name, operation, *args, **kwargs)
        return response.to_dict()

    @server.tool(description="Retrieve the active trusted task, mandatory requirements, quality objectives, and candidate format.")
    def get_task_context() -> dict[str, Any]:
        return invoke("get_task_context", ai.get_task_context)

    @server.tool(description="Retrieve registered mandatory rules or quality rules using optional rule, topic, room, and classification selectors.")
    def get_architectural_rules(
        rule_ids: list[str] | None = None,
        topics: list[str] | None = None,
        room_ids: list[str] | None = None,
        room_types: list[str] | None = None,
        classification: str | None = None,
    ) -> dict[str, Any]:
        return invoke("get_architectural_rules", ai.get_architectural_rules,
                      rule_ids=rule_ids or (), topics=topics or (), room_ids=room_ids or (),
                      room_types=room_types or (), classification=classification)

    @server.tool(description="Retrieve applicable enabled quality preferences, filtered by topic or room.")
    def get_quality_preferences(
        topics: list[str] | None = None,
        room_ids: list[str] | None = None,
        room_types: list[str] | None = None,
    ) -> dict[str, Any]:
        return invoke("get_quality_preferences", ai.get_quality_preferences,
                      topics=topics or (), room_ids=room_ids or (), room_types=room_types or ())

    @server.tool(description="Retrieve the accepted complete candidate JSON structure, conventions, limits, and examples.")
    def get_candidate_format(detail: str = "compact") -> dict[str, Any]:
        return invoke("get_candidate_format", ai.get_candidate_format, detail=detail)

    @server.tool(description="Compare trusted room area demand with buildable capacity; this necessary condition does not prove geometric feasibility.")
    def get_area_budget(targets: list[float] | None = None) -> dict[str, Any]:
        return invoke("get_area_budget", ai.get_area_budget, targets=targets or ())

    @server.tool(description="Find isolated rectangular dimension examples for a required room under trusted size constraints.")
    def get_room_dimensions(
        room_id: str,
        fixed_width: float | None = None,
        fixed_length: float | None = None,
        target_area: float | None = None,
        max_extent: dict[str, float] | list[float] | None = None,
        detail: str = "compact",
    ) -> dict[str, Any]:
        return invoke("get_room_dimensions", ai.get_room_dimensions, room_id,
                      fixed_width=fixed_width, fixed_length=fixed_length,
                      target_area=target_area, max_extent=max_extent, detail=detail)

    @server.tool(description="Retrieve trusted opening kinds, roles, dimensions, ownership, and compatibility requirements.")
    def get_opening_requirements(
        roles: list[str] | None = None,
        kinds: list[str] | None = None,
        room_types: list[str] | None = None,
        detail: str = "compact",
    ) -> dict[str, Any]:
        return invoke("get_opening_requirements", ai.get_opening_requirements,
                      roles=roles or (), kinds=kinds or (), room_types=room_types or (), detail=detail)

    @server.tool(description="Measure supplied room geometry and relationships in an incomplete candidate; results do not establish whole-plan validity.")
    def analyze_partial_candidate(
        candidate_document: str,
        room_ids: list[str] | None = None,
        room_pairs: list[list[str]] | None = None,
        topics: list[str] | None = None,
        include_remaining_space: bool = False,
    ) -> dict[str, Any]:
        return invoke("analyze_partial_candidate", ai.analyze_partial_candidate, candidate_document,
                      room_ids=room_ids, room_pairs=room_pairs, topics=topics,
                      include_remaining_space=include_remaining_space)

    @server.tool(description="Find bounded wall intervals that can accommodate a requested opening, with local assurance and limitations.")
    def get_opening_opportunities(
        candidate_document: str,
        role: str,
        kind: str | None = None,
        room_ids: list[str] | None = None,
        room_pairs: list[list[str]] | None = None,
        width: float | None = None,
        max_segments: int = 128,
    ) -> dict[str, Any]:
        return invoke("get_opening_opportunities", ai.get_opening_opportunities, candidate_document,
                      role=role, kind=kind, room_ids=room_ids or (), room_pairs=room_pairs or (),
                      width=width, max_segments=max_segments)

    @server.tool(description="Analyze submitted adjacency, openings, reachability, and hallway clearance without making unsupported completeness claims.")
    def get_connectivity(candidate_document: str) -> dict[str, Any]:
        return invoke("get_connectivity", ai.get_connectivity, candidate_document)

    @server.tool(description="Submit one complete candidate to the canonical V3 evaluator under the host-selected trusted context. Each submission consumes one evaluation budget unit.")
    def evaluate_candidate(candidate_document: str) -> dict[str, Any]:
        return invoke("evaluate_candidate", ai.evaluate_candidate, candidate_document)

    @server.tool(description="Retrieve selected evidence from a retained evaluation snapshot without re-evaluating its candidate; remains available after design budgets expire.")
    def get_evaluation_details(
        evaluation_id: str,
        rule_ids: list[str] | None = None,
        finding_refs: list[str] | None = None,
        room_ids: list[str] | None = None,
        opening_ids: list[str] | None = None,
        domains: list[str] | None = None,
        classification: str | None = None,
    ) -> dict[str, Any]:
        return invoke("get_evaluation_details", ai.get_evaluation_details, evaluation_id,
                      rule_ids=rule_ids or (), finding_refs=finding_refs or (),
                      room_ids=room_ids or (), opening_ids=opening_ids or (),
                      domains=domains or (), classification=classification)

    @server.tool(description="Return experiment status, elapsed time, remaining budgets, best valid score, and target achievement.")
    def get_experiment_status() -> dict[str, Any]:
        return ai.Response("get_experiment_status", context.id, ai.OperationStatus.OK,
                           data=session.status()).to_dict()

    @server.tool(description="Report that design work is complete. The server retains and reports its best valid evaluated candidate automatically.")
    def complete_experiment(note: str | None = None) -> dict[str, Any]:
        session.complete(note)
        return ai.Response("complete_experiment", context.id, ai.OperationStatus.OK,
                           data=session.status()).to_dict()

    return server, session


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the trusted V3 floor-plan MCP server over local stdio.")
    parser.add_argument("--experiment-id", required=True, help="unique experiment identity")
    parser.add_argument("--requirements", type=Path, default=_DEFAULTS / "requirements.default.toml",
                        help="trusted requirements document (.toml or .json)")
    parser.add_argument("--policy", type=Path, default=_DEFAULTS / "configuration.default.toml",
                        help="trusted V3 policy profile (.toml)")
    parser.add_argument("--target-quality-score", type=float, default=90)
    parser.add_argument("--max-duration-seconds", type=int, default=1200)
    parser.add_argument("--max-evaluations", type=int, default=30)
    parser.add_argument("--recording-root", type=Path, default=_RECORDING_DEFAULT)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(stream=__import__("sys").stderr, level=logging.INFO)
    server, session = create_mcp_server(
        experiment_id=args.experiment_id,
        requirements_path=args.requirements,
        policy_path=args.policy,
        target_quality_score=args.target_quality_score,
        max_duration_seconds=args.max_duration_seconds,
        max_evaluations=args.max_evaluations,
        recording_root=args.recording_root,
    )
    try:
        server.run(transport="stdio")
    except KeyboardInterrupt:
        session.interrupt()
    except Exception as exc:
        session.fail(str(exc))
        _LOG.exception("V3 MCP server failed")
        return 1
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
