"""Independent critical and functional scoring, local to T01A."""

from dataclasses import dataclass, replace
from math import nextafter, sqrt

from shapely.geometry import Point

from fpg_core.candidate_scoring import (
    CandidateScoreManager, CandidateScoringInput, CirculationQualityEvaluator,
    EvaluationStatus, EvaluatorCategory, EvaluatorRegistry,
    ExteriorClearanceEvaluator, FindingSeverity, ScoreFinding, ScoringConfig,
    ScoringResult, SpatialDistributionEvaluator, SpatialOccupancyEvaluator,
    ZoneSuitabilityEvaluator,
)
from fpg_core.domain import ExecutionMode
from fpg_lab.foundation.core_integration.adapter import FpgCoreAdapter

from .group_purity import TrialFunctionalGroupPurityEvaluator


class TrialExteriorClearanceEvaluator(ExteriorClearanceEvaluator):
    """Preserve Core geometry; report each configured rule even without debug."""

    def evaluate(self, context, settings):
        result = super().evaluate(replace(context, mode=ExecutionMode.DEBUG), settings)
        applicable = {row["rule_index"]: row for row in (result.details or {}).get("rules", [])}
        findings = list(result.findings)
        failed = False
        for index, rule in enumerate(settings["rules"]):
            label = " or ".join(t.value for t in rule.room_types) + " / " + rule.direction.value
            row = applicable.get(index)
            if row is None:
                message, severity = f"{label}: not applicable", FindingSeverity.INFO
            else:
                selected = set(row["selected_room_ids"])
                passed = len(selected) == rule.required_clear_room_count and all(
                    room["obstructed_width"] == 0
                    for room in row["rooms"] if room["room_id"] in selected
                )
                failed |= not passed
                message = f"{label}: {row['score']:.2f}/100 ({'passed' if passed else 'failed'})"
                severity = FindingSeverity.INFO if passed else FindingSeverity.WARNING
            findings.append(ScoreFinding("CLEARANCE_RULE_RESULT", message, severity))
        # A tiny nonzero obstruction must not round up to a critical pass.
        score = result.score
        if failed and score == 100:
            score = nextafter(100.0, 0.0)
        debug = context.mode is ExecutionMode.DEBUG
        return replace(result, score=score, findings=tuple(findings),
                       metrics=result.metrics if debug else {}, details=result.details if debug else None)


class TrialSpatialOccupancyEvaluator(SpatialOccupancyEvaluator):
    """Scale only the occupancy footprint areas, never the shared context."""

    def evaluate(self, context, settings):
        scale = settings.get("footprint_area_scale", 1.0)
        exempt = set(settings.get("scaling_exempt_room_types", ()))
        if scale == 1.0:
            return super().evaluate(context, settings)
        footprints, circles = {}, {}
        for key, footprint in context.derived["footprints"].items():
            factor = 1.0 if footprint.point.room_type.value in exempt else scale
            footprints[key] = replace(
                footprint, radius=footprint.radius * sqrt(factor),
                allocated_area=footprint.allocated_area * factor,
            )
            circles[key] = (context.derived["circles"][key] if factor == 1.0 else
                            Point(footprint.point.x, footprint.point.y).buffer(footprints[key].radius))
        local = replace(context, derived={**context.derived, "footprints": footprints, "circles": circles})
        return super().evaluate(local, settings)


@dataclass(frozen=True, slots=True, kw_only=True)
class TrialScoringResult(ScoringResult):
    critical_score: float | None
    functional_score: float


def separate_scores(result, rules):
    """Reweight within each category, without allowing critical compensation."""
    by_key = {rule.key: rule for rule in rules}
    executions = []
    scores = {}
    failures = []
    for category in (EvaluatorCategory.CRITICAL, EvaluatorCategory.QUALITY):
        items = [item for item in result.evaluator_results if by_key[item.evaluator_key].category is category]
        total = sum(item.configured_weight for item in items if item.status is EvaluationStatus.COMPLETED)
        score = 0.0
        for item in items:
            rule = by_key[item.evaluator_key]
            applicable = item.status is EvaluationStatus.COMPLETED
            weight = item.configured_weight / total if applicable and total else 0.0
            contribution = (item.raw_score or 0.0) * weight
            score += contribution
            passed = None
            if category is EvaluatorCategory.CRITICAL:
                passed = (item.status is EvaluationStatus.NOT_APPLICABLE or
                          (applicable and item.raw_score >= rule.minimum_score))
                if not passed:
                    failures.append(str(item.evaluator_key))
            executions.append(replace(
                item, category=category, normalized_weight=weight, contribution=contribution,
                threshold=rule.minimum_score, passed_threshold=passed,
            ))
        scores[category] = min(100.0, max(0.0, score)) if total else None
    functional = scores[EvaluatorCategory.QUALITY] or 0.0
    reason = "Critical check failed: " + ", ".join(failures) if failures else None
    findings = result.findings + (
        (ScoreFinding("CRITICAL_EVALUATOR_FAILED", reason, FindingSeverity.ERROR),) if reason else ()
    )
    return TrialScoringResult(
        total_score=functional, passed_critical_checks=not failures, stopped_early=False,
        stop_reason=reason, evaluator_results=tuple(executions), findings=findings,
        critical_score=scores[EvaluatorCategory.CRITICAL], functional_score=functional,
    )


class TrialAdapter(FpgCoreAdapter):
    """Reuse Core preprocessing/circulation and all evaluator extension contracts."""

    def __init__(self, configuration, extras):
        super().__init__(configuration)
        config = self._required("candidate_scoring")
        self.rules = tuple(replace(rule, settings={**rule.settings, **extras.get(str(rule.key), {})})
                           for rule in config.evaluator_rules)
        registry = EvaluatorRegistry((
            ZoneSuitabilityEvaluator(), TrialExteriorClearanceEvaluator(),
            CirculationQualityEvaluator(), SpatialDistributionEvaluator(),
            TrialSpatialOccupancyEvaluator(), TrialFunctionalGroupPurityEvaluator(),
        ))
        # Run all enabled rules once through Core's manager. Only aggregation
        # and acceptance are trial-specific; even failed candidates get both scores.
        self.manager = CandidateScoreManager(registry, ScoringConfig(
            evaluator_rules=tuple(replace(rule, category=EvaluatorCategory.QUALITY, minimum_score=None)
                                  for rule in self.rules),
            fail_fast_on_critical_failure=False,
        ))

    def score_candidate(self, specification, circulation_execution, *, debug):
        circulation = circulation_execution.result
        result = self.manager.score(CandidateScoringInput(
            specification=specification, candidate=circulation.candidate,
            final_circulation=circulation.final_circulation,
            hallway_classifications=circulation.hallway_classifications,
        ), mode=self.execution_mode(debug=debug))
        return separate_scores(result, self.rules)
