from __future__ import annotations

from dataclasses import replace

from ..domain import FloorPlan, FloorPlanGenerationSpec, RoomType
from .config import EvaluatorRule, FloorPlanScoringConfig, ScoringGroupRule
from .context import (
    ScoringContext,
    ScoringContextFactory,
)
from .contracts import EvaluatorDiagnostic, FloorPlanScoringDetails
from .evaluators import (
    BEDROOM_QUALITY_KEY,
    ENCLOSED_VOIDS_KEY,
    INWARD_RECESS_KEY,
    LIVING_ROOM_BALANCE_KEY,
    RoomRelationshipQualitySettings,
    RoomSizeConsistencySettings,
)
from .exceptions import (
    EvaluatorContractError,
    EvaluatorExecutionError,
    FloorPlanScoringError,
)
from .registry import EvaluatorRegistry
from .types import (
    CRITICAL_GROUP,
    EvaluationStatus,
    EvaluatorExecutionResult,
    EvaluatorScoreSummary,
    EvaluatorKey,
    FindingSeverity,
    FloorPlanScoringResult,
    GroupStatus,
    ScoreFinding,
    ScoreMetric,
    ScoringGroupResult,
)
from .validation import validate_config, validate_evaluator_result


class FloorPlanScoreManager:
    def __init__(
        self,
        registry: EvaluatorRegistry,
        config: FloorPlanScoringConfig,
        context_factory: ScoringContextFactory | None = None,
    ) -> None:
        self._registry = registry
        self._config = config
        self._context_factory = context_factory or ScoringContextFactory()
        validate_config(config, registry)

    def score(
        self,
        floor_plan: FloorPlan,
        specification: FloorPlanGenerationSpec,
        *,
        include_details: bool,
    ) -> tuple[FloorPlanScoringResult, FloorPlanScoringDetails | None]:
        context = self._context_factory.build(
            floor_plan,
            specification,
            include_details=include_details,
        )
        context = replace(context, _scoring_config=self._config)
        groups = self._ordered_groups()
        rules_by_group = {
            str(group.key): self._ordered_rules(group) for group in groups
        }
        configured_allocations = self._group_allocations(groups)
        executions_by_group: dict[str, list[EvaluatorExecutionResult]] = {}

        critical_group = next(group for group in groups if group.key == CRITICAL_GROUP)
        critical_rules = rules_by_group[str(CRITICAL_GROUP)]
        critical_executions = [self._execute(rule, context) for rule in critical_rules]
        executions_by_group[str(CRITICAL_GROUP)] = critical_executions
        if not any(
            execution.status is EvaluationStatus.COMPLETED
            for execution in critical_executions
        ):
            raise EvaluatorExecutionError(
                "The critical scoring group produced no applicable evaluator results."
            )
        critical_failed = any(
            execution.status is EvaluationStatus.COMPLETED
            and execution.passed_threshold is False
            for execution in critical_executions
        )

        if critical_failed:
            weighted_critical, critical_result = self._score_group(
                critical_group,
                critical_executions,
                configured_allocations[str(CRITICAL_GROUP)],
                failed=True,
            )
            critical_evaluator_results = list(weighted_critical)
            critical_group_results = [critical_result]
            for group in groups:
                if group.key == CRITICAL_GROUP:
                    continue
                reason = "Skipped because the critical scoring group failed."
                skipped = [
                    self._skipped(rule, reason)
                    for rule in rules_by_group[str(group.key)]
                ]
                critical_evaluator_results.extend(skipped)
                critical_group_results.append(
                    ScoringGroupResult(
                        group_key=group.key,
                        status=GroupStatus.SKIPPED,
                        normalized_maximum=configured_allocations[str(group.key)],
                        raw_score=None,
                        contribution=0.0,
                    )
                )
            failure_metrics = (
                ScoreMetric("critical_group_score", critical_result.raw_score or 0.0),
                ScoreMetric(
                    "earned_critical_contribution", critical_result.contribution
                ),
            )
            failure = ScoreFinding(
                code="CRITICAL_SCORING_FAILED",
                message="One or more critical floor-plan evaluators failed.",
                severity=FindingSeverity.ERROR,
            )
            result = FloorPlanScoringResult(
                total_score=_clamp_total(critical_result.contribution),
                passed_critical=False,
                critical_failure=failure,
                group_results=tuple(critical_group_results),
                evaluator_results=tuple(
                    self._essential_evaluator_result(item)
                    for item in critical_evaluator_results
                ),
            )
            details = (
                FloorPlanScoringDetails(
                    evaluator_results=tuple(critical_evaluator_results),
                    findings=(replace(failure, metrics=failure_metrics),),
                )
                if include_details
                else None
            )
            return result, details

        for group in groups:
            if group.key == CRITICAL_GROUP:
                continue
            executions_by_group[str(group.key)] = [
                self._execute(rule, context) for rule in rules_by_group[str(group.key)]
            ]

        applicable_groups = [
            group
            for group in groups
            if any(
                execution.status is EvaluationStatus.COMPLETED
                for execution in executions_by_group[str(group.key)]
            )
        ]
        final_allocations = self._group_allocations(applicable_groups)
        evaluator_results: list[EvaluatorExecutionResult] = []
        group_results: list[ScoringGroupResult] = []
        for group in groups:
            executions = executions_by_group[str(group.key)]
            allocation = final_allocations.get(str(group.key), 0.0)
            weighted, group_result = self._score_group(
                group,
                executions,
                allocation,
                failed=False,
            )
            evaluator_results.extend(weighted)
            group_results.append(group_result)

        total_score = _clamp_total(sum(group.contribution for group in group_results))
        result = FloorPlanScoringResult(
            total_score=total_score,
            passed_critical=True,
            critical_failure=None,
            group_results=tuple(group_results),
            evaluator_results=tuple(
                self._essential_evaluator_result(item) for item in evaluator_results
            ),
        )
        details = (
            FloorPlanScoringDetails(
                evaluator_results=tuple(evaluator_results),
            )
            if include_details
            else None
        )
        return result, details

    @staticmethod
    def _essential_evaluator_result(
        item: EvaluatorExecutionResult,
    ) -> EvaluatorScoreSummary:
        return EvaluatorScoreSummary(
            evaluator_key=item.evaluator_key,
            group_key=item.group_key,
            status=item.status,
            raw_score=item.raw_score,
            configured_weight=item.configured_weight,
            normalized_weight=item.normalized_weight,
            contribution=item.contribution,
            threshold=item.threshold,
            passed_threshold=item.passed_threshold,
        )

    def diagnose(
        self,
        floor_plan: FloorPlan,
        specification: FloorPlanGenerationSpec,
        skipped: set[EvaluatorKey],
    ) -> tuple[EvaluatorDiagnostic, ...]:
        if not skipped:
            return ()
        context = self._context_factory.build(
            floor_plan, specification, include_details=True
        )
        context = replace(context, _scoring_config=self._config)
        results = []
        for group in self._ordered_groups():
            for rule in self._ordered_rules(group):
                if rule.key not in skipped:
                    continue
                reason = _unavailable_inputs(rule, context)
                if reason:
                    results.append(
                        EvaluatorDiagnostic(rule.key, "unavailable", error=reason)
                    )
                    continue
                try:
                    evaluation = self._execute(rule, context)
                except FloorPlanScoringError as exc:
                    results.append(
                        EvaluatorDiagnostic(rule.key, "failed", error=str(exc))
                    )
                    continue
                if evaluation.status is EvaluationStatus.COMPLETED:
                    results.append(
                        EvaluatorDiagnostic(rule.key, "completed", evaluation)
                    )
                elif evaluation.status is EvaluationStatus.NOT_APPLICABLE:
                    results.append(
                        EvaluatorDiagnostic(rule.key, "not_applicable", evaluation)
                    )
                else:
                    results.append(
                        EvaluatorDiagnostic(rule.key, "unavailable", evaluation)
                    )
        return tuple(results)

    def _execute(
        self,
        rule: EvaluatorRule,
        context: ScoringContext,
    ) -> EvaluatorExecutionResult:
        evaluator = self._registry.get(rule.key)
        try:
            raw_result = evaluator.evaluate(context, rule.settings)
        except FloorPlanScoringError:
            raise
        except Exception as exc:
            raise EvaluatorExecutionError(
                f"Evaluator '{rule.key}' failed unexpectedly: {exc}"
            ) from exc
        try:
            result = validate_evaluator_result(str(rule.key), raw_result)
        except EvaluatorContractError:
            raise

        passed_threshold: bool | None = None
        if (
            rule.group_key == CRITICAL_GROUP
            and result.status is EvaluationStatus.COMPLETED
        ):
            assert result.score is not None
            assert rule.minimum_score is not None
            passed_threshold = result.score >= rule.minimum_score
        details_enabled = context.include_details
        findings = (
            result.findings
            if details_enabled
            else tuple(replace(finding, metrics=()) for finding in result.findings)
        )
        return EvaluatorExecutionResult(
            evaluator_key=rule.key,
            group_key=rule.group_key,
            status=result.status,
            raw_score=result.score,
            configured_weight=rule.weight,
            threshold=rule.minimum_score,
            passed_threshold=passed_threshold,
            findings=findings,
            metrics=result.metrics if details_enabled else (),
            visualization_payload=(
                result.visualization_payload if details_enabled else None
            ),
        )

    @staticmethod
    def _score_group(
        group: ScoringGroupRule,
        executions: list[EvaluatorExecutionResult],
        allocation: float,
        *,
        failed: bool,
    ) -> tuple[list[EvaluatorExecutionResult], ScoringGroupResult]:
        applicable = [
            execution
            for execution in executions
            if execution.status is EvaluationStatus.COMPLETED
        ]
        if not applicable:
            return executions, ScoringGroupResult(
                group_key=group.key,
                status=GroupStatus.NOT_APPLICABLE,
                normalized_maximum=0.0,
                raw_score=None,
                contribution=0.0,
            )

        total_weight = sum(execution.configured_weight for execution in applicable)
        weighted: list[EvaluatorExecutionResult] = []
        raw_group_score = 0.0
        contribution = 0.0
        for execution in executions:
            if execution.status is not EvaluationStatus.COMPLETED:
                weighted.append(execution)
                continue
            normalized_weight = execution.configured_weight / total_weight
            raw_score = execution.raw_score or 0.0
            evaluator_contribution = allocation * normalized_weight * raw_score / 100.0
            raw_group_score += normalized_weight * raw_score
            contribution += evaluator_contribution
            weighted.append(
                replace(
                    execution,
                    normalized_weight=normalized_weight,
                    contribution=evaluator_contribution,
                )
            )
        return weighted, ScoringGroupResult(
            group_key=group.key,
            status=GroupStatus.FAILED if failed else GroupStatus.COMPLETED,
            normalized_maximum=allocation,
            raw_score=raw_group_score,
            contribution=contribution,
        )

    @staticmethod
    def _skipped(rule: EvaluatorRule, reason: str) -> EvaluatorExecutionResult:
        return EvaluatorExecutionResult(
            evaluator_key=rule.key,
            group_key=rule.group_key,
            status=EvaluationStatus.SKIPPED,
            raw_score=None,
            configured_weight=rule.weight,
            threshold=rule.minimum_score,
            findings=(
                ScoreFinding(
                    code="SKIPPED_AFTER_CRITICAL_FAILURE",
                    message=reason,
                    severity=FindingSeverity.WARNING,
                ),
            ),
        )

    def _ordered_groups(self) -> list[ScoringGroupRule]:
        return sorted(
            (group for group in self._config.groups if group.enabled),
            key=lambda group: (group.order, str(group.key)),
        )

    def _ordered_rules(self, group: ScoringGroupRule) -> list[EvaluatorRule]:
        return sorted(
            (
                rule
                for rule in self._config.evaluators
                if rule.enabled and rule.group_key == group.key
            ),
            key=lambda rule: (rule.order, str(rule.key)),
        )

    def _group_allocations(self, groups: list[ScoringGroupRule]) -> dict[str, float]:
        weights = {
            str(group.key): (0.0 if self._config.critical_gates_only and group.key == CRITICAL_GROUP
                             else group.weight)
            for group in groups
        }
        total_weight = sum(weights.values())
        return {key: (100.0 * weight / total_weight if total_weight else 0.0)
                for key, weight in weights.items()}


def _unavailable_inputs(rule: EvaluatorRule, context: ScoringContext) -> str | None:
    if rule.key in (ENCLOSED_VOIDS_KEY, INWARD_RECESS_KEY):
        if context.room_union is None or not context.room_union.is_valid:
            return "A valid room union is required."

    room_types = {room.room_type for room in context.rooms}
    relevant_types: set[RoomType] = set()
    if isinstance(rule.settings, RoomSizeConsistencySettings):
        for relation_rule in rule.settings.relation_rules:
            pair = {relation_rule.reference_type, relation_rule.compared_type}
            if pair <= room_types:
                relevant_types.update(pair)
        for consistency in rule.settings.consistency_rules:
            if (
                sum(room.room_type == consistency.room_type for room in context.rooms)
                >= 2
            ):
                relevant_types.add(consistency.room_type)
    elif isinstance(rule.settings, RoomRelationshipQualitySettings):
        for proximity in rule.settings.proximity_rules:
            pair = {proximity.source_type, proximity.target_type}
            if (
                proximity.enabled
                and pair <= room_types
                and sum(room.room_type in pair for room in context.rooms) >= 2
            ):
                relevant_types.update(pair)
        for clustering in rule.settings.clustering_rules:
            if (
                clustering.enabled
                and set(clustering.room_types) <= room_types
                and sum(
                    room.room_type in clustering.room_types for room in context.rooms
                )
                >= 2
            ):
                relevant_types.update(clustering.room_types)
    elif rule.key == BEDROOM_QUALITY_KEY:
        relevant_types = {RoomType.BEDROOM}
    elif rule.key == LIVING_ROOM_BALANCE_KEY and RoomType.LIVING_ROOM in room_types:
        relevant_types = room_types

    invalid_ids = [
        room.room_id
        for room in context.rooms
        if room.room_type in relevant_types
        and (not room.polygon.is_valid or room.area <= 0)
    ]
    if invalid_ids:
        return "Valid room geometry is required for " + ", ".join(invalid_ids) + "."
    return None


def _clamp_total(value: float) -> float:
    numeric = float(value)
    if abs(numeric) <= 1e-12:
        return 0.0
    if abs(numeric - 100.0) <= 1e-12:
        return 100.0
    return min(100.0, max(0.0, numeric))
