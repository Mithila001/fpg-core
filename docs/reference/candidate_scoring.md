# Candidate Scoring

> **Consumer documentation.** Package-wide conventions, execution envelopes, units, and versioning are in the [consumer guide](../API_GUIDE.md); shared domain contracts are in [shared contracts](shared_contracts.md). Implementation rationale is maintained in the internal architecture and feature notes. Examples that reference `example_*` values use the [reusable example fixtures](../API_GUIDE.md#reusable-example-fixtures).

## Purpose

Scores a candidate hint map on a 0..100 scale using independently configurable
critical and quality evaluators. Built-ins cover relative zone suitability, exterior
clearance, spatial occupancy, circulation quality, and functional group purity; spatial distribution remains available for comparison. Use it to rank
candidate points before room geometry exists.

## Public API

```python
evaluate_candidate(
    scoring_input: CandidateScoringInput,
    *, registry: EvaluatorRegistry,
    config: ScoringConfig,
    context_factory: ScoringContextFactory | None = None,
    include_details: bool = False,
) -> ScoringResult

create_default_registry() -> EvaluatorRegistry
create_default_config(*, zone_suitability_config=None) -> ScoringConfig
```

The feature root also exports evaluator keys/classes, registry/manager/context
extension contracts, rules/settings, result/finding/status contracts, and `include_details=True` detail
types.

`CandidateScoreManager(registry, config, context_factory=None)` is the reusable
object form; its operation is `score(scoring_input, *,
include_details=False) -> ScoringResult`.
`ScoringContextFactory.build(scoring_input) -> ScoringContext` constructs
the normalized evaluator context. Registry method signatures are in the extension
section.

## Inputs

`CandidateScoringInput(specification, candidate, hallway_classifications=(), final_circulation=None)` requires
typed matching contracts and unique hallway classification identities. Each
`EvaluatorRule(key, category, enabled=True, order=0, weight=1.0,
minimum_score=None, settings={})` selects a registered evaluator.

## Configuration

- `ScoringConfig.evaluator_rules` must be non-empty and unique. Enabled quality rules
  need positive weights; critical rules need a 0..100 `minimum_score`.
- `fail_fast_on_critical_failure=True` skips later evaluation after a failed critical
  threshold. Not-applicable quality evaluators are excluded and remaining weights
  normalized. Evaluator exceptions and explicit error results raise
  `EvaluatorExecutionError`.
- `ZoneSuitabilityConfig(zone_count_per_axis=3, falloff_multiplier=1.5,
  valid_zones=DEFAULT_VALID_ZONES)` uses 1-based cells; a larger falloff multiplier
  penalizes distance from preferred cells faster.

| `DEFAULT_VALID_ZONES` room type | Exact 1-based `(x, y)` cells |
|---|---|
| `BEDROOM` | `(1,1)`, `(2,1)`, `(3,1)`, `(1,2)`, `(2,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `BATHROOM` | `(1,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `ATTACHED_BATHROOM` | `(1,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `LIVING_ROOM` | `(1,1)`, `(2,1)`, `(3,1)`, `(1,2)`, `(2,2)`, `(3,2)` |
| `KITCHEN` | `(1,2)`, `(2,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `DINING_ROOM` | `(1,2)`, `(2,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `HALLWAY` | `(1,2)`, `(2,2)`, `(3,2)`, `(1,3)`, `(2,3)`, `(3,3)` |
| `VERANDA` | `(1,1)`, `(2,1)`, `(3,1)` |
| `GARAGE` | `(1,1)`, `(3,1)` |
- `ExteriorClearanceRule` selects room types, a required number of distinct source
  rooms and an exterior direction. `clearance_width` remains a legacy required
  constructor argument but is ignored: the projected width is each source circle's
  diameter. Blocker-circle intersections are projected to lateral intervals and
  their union determines the continuous clearance score. Multiple hallway hints
  count as one room, using its best hint. A rule averages its highest-scoring
  required number of rooms, with missing rooms contributing zero; no eligible
  rooms makes the rule inapplicable. Clearance is a preference, not a guarantee of
  wall contact.
- `spatial_occupancy` averages the scores of all hint circles. Each score is 100
  times one minus the union of overlap inside the floor and the overflow outside it,
  divided by the same polygonal circle area. `include_details=True` details contain room identity,
  center, allocated area, radius, overlap and overflow ratios, and score.
- `circulation_quality` combines applicable proximity, route efficiency, and traffic
  separation at weights 0.5, 0.3, and 0.2. `proximity_preferences` maps sorted
  room-type pairs (such as `attached_bathroom:bedroom`) to preferred and zero-score
  distances in project units, as pairs or mappings with `preferred_distance` and
  `zero_score_distance`. Scores fall linearly between these distances. Route pairs
  are counted once using route importance. Efficiency uses the Manhattan reference
  cost divided by movement, perimeter and turn costs; traffic separation retains
  the configurable single/multiple hallway mixing multipliers. Legacy route-distance
  policies do not affect this score. `include_details=True` details expose each component and pair.
- `functional_group_purity` averages group results combining purity and MST-edge
  boundary-distance compactness with equal weights. Defaults are a bedrooms group,
  direct and regional intrusion penalties of 1.0 and 0.5, `connection_tolerance=5`,
  and compactness preferred and zero-score distances of 5 and 30 project units.
  Actual bedroom-to-attached-bathroom relations exempt the assigned bathroom from
  intrusion, but do not exempt it from occupancy overlap. `include_details=True` details expose
  both components, MST edges, hull and intrusions.

The initial physical proximity preferences are experimental, in project units:

| Pair | Preferred | Zero score |
|---|---:|---:|
| Attached bathroom / assigned bedroom | 2 | 20 |
| Living / veranda | 0 | 30 |
| Kitchen / dining | 5 | 30 |
| Living / kitchen | 10 | 50 |
| Living / dining | 5 | 35 |
| Bedroom / common bathroom | 10 | 50 |
| Living / bedroom | 10 | 60 |
| Living / common bathroom | 10 | 50 |
| Garage / kitchen | 15 | 60 |
| Garage / living | 5 | 40 |
| Garage / veranda | 5 | 35 |

Room circles use resolved `RoomSizeSpec` values. Reserve every preprocessed hallway's
minimum area, then allocate each non-hallway room its minimum plus a common fraction
of its available expansion, clamped to 0..1. Hallway radius is half its maximum
width. Pass the **full preprocessed specification** to scoring even if circulation
removed hallway hints; pass the candidate-specific specification only to the solver.
An insufficient minimum-area budget raises `ScoringInputError` while constructing the
scoring context, rather than failing a positioning evaluator. Preprocessing normally
rejects such a floor before search.

Spatial-distribution settings are passed in the evaluator rule mapping. Defaults are
  `nnd_weight=0.4`, `coverage_weight=0.6`, `nnd_cv_sensitivity=8`,
  `sample_count_per_axis=20`, and `gap_zero_score_ratio=1.5`; both weights must be
  non-negative with a positive sum, sensitivities positive, and samples at least 2.

## Recommended values

Start with `create_default_config()` and `create_default_registry()`. It uses weights
1.0 for each of the five active evaluators, with spatial distribution disabled; these are
package baselines, not universal architectural standards. Use `include_details=True` metrics to
calibrate project-specific zones and weights.

## Outputs

`ScoringResult` contains `total_score` (0..100), `passed_critical_checks`,
`stopped_early`, optional `stop_reason`, evaluator executions, and findings. Each
execution reports raw score, configured/normalized weight, contribution, optional
threshold result, and status. `include_details=True` mode includes evaluator metrics/details;
`include_details=False` deliberately removes them.
The redesigned clearance evaluator returns a `include_details=True` mapping containing `rules`,
each with `projections`, blockers, bounds, obstructed width and scores. The
previously exported clearance detail dataclasses remain available for historical
consumers but are not produced by the redesigned evaluator.

## Errors / failure conditions

Handle the exception classes importable from
`fpg_core.candidate_scoring.exceptions` for invalid input/configuration,
registration, and evaluator contract violations. Missing evaluator keys, duplicate
rules, bad weights/thresholds/settings, non-finite/out-of-range scores, or `include_details=True` data
returned in `include_details=False` are invalid. Individual evaluators may be `NOT_APPLICABLE`.

## Usage example

```python
from fpg_core.candidate_scoring import (
    CandidateScoringRequest,
    create_default_config,
    create_default_registry,
    evaluate_candidate,
)

from fpg_core.candidate_circulation import (
    CandidateCirculationConfig, CandidateCirculationRequest, RoutingCostProfile,
    refine_candidate_circulation,
)

circulation = refine_candidate_circulation(CandidateCirculationRequest(
    example_candidate,
), config=CandidateCirculationConfig(
        costs=RoutingCostProfile(2.0, 0.75, 0.35, 1.5, 8.0),
        route_rules=(example_route_rule,),
        always_traversable_room_types=(RoomType.HALLWAY,),
)).result
result = evaluate_candidate(
    CandidateScoringRequest(example_specification, circulation.candidate,
                            circulation.hallway_classifications, circulation.final_circulation),
    registry=create_default_registry(),
    config=create_default_config(),
)
if result.result.passed_critical_checks:
    ranking_score = result.result.total_score
```

## Important behavioral notes

Pass `final_circulation` from the circulation result into `CandidateScoringRequest`
for circulation scoring; without it that evaluator is not applicable. Candidate
scoring returns `FeatureExecution[ScoringResult, CandidateScoringDetails]`.


## Warnings / diagnostics

Candidate Scoring communicates non-fatal observations through structured `ScoreFinding` values. `FindingSeverity` values are `info`, `warning`, and `error`. `ScoringResult.findings` contains manager-level findings, while evaluator execution results may contain evaluator findings. In ``include_details=True``, evaluator `metrics` and `details` payloads may be populated; in ``include_details=False`` those diagnostic payloads are intentionally stripped/empty while normal scores/findings remain consumer-visible as documented. Candidate Scoring is the current execution-envelope exception: it returns `ScoringResult` directly rather than `FeatureExecution`.

## Public Export Inventory

### `fpg_core.candidate_scoring` exports (48)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `CandidateEvaluator` | class/interface/registry | `()` | Contract implemented by every candidate-scoring evaluator. |
| `CandidateScoreManager` | class/interface/registry | `(registry: 'EvaluatorRegistry', config: 'ScoringConfig', context_factory: 'ScoringContextFactory \| None' = None) -> 'None'` | Runs configured evaluator stages and calculates the final score. |
| `CandidateScoringInput` | dataclass/contract | `(specification: 'FloorPlanGenerationSpec', candidate: 'CandidateMap', hallway_classifications: 'tuple[HallwayClassification, ...]' = (), final_circulation: 'FinalCirculation | None' = None) -> None` | One generation specification, candidate, and optional hallway tags. |
| `ClearanceCorridorBounds` | `min_x`, `min_y`, `max_x`, `max_y` |
| `ClearanceCorridorDebug` | dataclass/contract | `(rule_index: 'int', point_id: 'str', source_room_id: 'str', room_name: 'str', room_type: 'RoomType', hint_x: 'float', hint_y: 'float', direction: 'LandSide', bounds: 'ClearanceCorridorBounds', blocker_point_ids: 'tuple[str, ...]', blocker_room_ids: 'tuple[str, ...]', is_clear: 'bool', selected_for_score: 'bool') -> None` | Point-level exterior-clearance geometry collected in `include_details=True` mode. |
| `DEFAULT_VALID_ZONES` | constant/type alias | `mappingproxy instance` | Documented in the corresponding feature/shared section. |
| `CIRCULATION_QUALITY_KEY` | constant/type alias | `'circulation_quality'` | Final circulation evaluator key. |
| `FUNCTIONAL_GROUP_PURITY_KEY` | constant/type alias | `'functional_group_purity'` | Group purity evaluator key. |
| `CirculationQualityEvaluator` | class/interface/registry | `()` | Scores final routes and traffic separation. |
| `FunctionalGroupPurityEvaluator` | class/interface/registry | `()` | Scores functional group purity. |
| `EXTERIOR_CLEARANCE_KEY` | constant/type alias | `'exterior_clearance'` | Documented in the corresponding feature/shared section. |
| `EvaluationStatus` | `COMPLETED`, `NOT_APPLICABLE`, `SKIPPED`, `ERROR` |
| `EvaluatorCategory` | `CRITICAL`, `QUALITY` |
| `EvaluatorExecutionError` | exception | `constructor has no separately inspectable signature` | Raised when an evaluator fails to execute successfully. |
| `EvaluatorExecutionResult` | `evaluator_key`, `category`, `status`, `raw_score`, `configured_weight`, `normalized_weight`, `contribution`, `threshold`, `passed_threshold`, `findings`, `metrics`, `details` |
| `EvaluatorKey` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `EvaluatorRegistry` | class/interface/registry | `(evaluators: 'Iterable[CandidateEvaluator]' = ()) -> 'None'` | Maps stable evaluator keys to evaluator implementations. |
| `EvaluatorResult` | `evaluator_key`, `status`, `score`, `findings`, `metrics`, `details` |
| `EvaluatorRule` | `key`, `category`, `enabled`, `order`, `weight`, `minimum_score`, `settings` |
| `ExteriorClearanceDetails` | `floor_width`, `floor_length`, `rule_evaluations`, `corridors` |
| `ExteriorClearanceEvaluator` | class/interface/registry | `()` | Scores directional no-hint-point corridors from hints to the boundary. |
| `ExteriorClearanceRoomEvaluation` | `source_room_id`, `room_name`, `room_type`, `point_ids`, `clear_point_ids`, `qualifies`, `selected_for_score` |
| `ExteriorClearanceRule` | `room_types`, `required_clear_room_count`, `clearance_width`, `direction` |
| `ExteriorClearanceRuleEvaluation` | `rule_index`, `room_types`, `required_clear_room_count`, `clearance_width`, `direction`, `applicable`, `eligible_room_count`, `clear_room_count`, `score`, `room_evaluations` |
| `FindingSeverity` | `INFO`, `WARNING`, `ERROR` |
| `SPATIAL_OCCUPANCY_KEY` | constant/type alias | `'spatial_occupancy'` | Key for continuous footprint occupancy scoring. |
| `SpatialOccupancyEvaluator` | class/interface/registry | `()` | Scores footprint overlap and overflow. |
| `SPATIAL_DISTRIBUTION_KEY` | constant/type alias | `'spatial_distribution'` | Documented in the corresponding feature/shared section. |
| `ScoreFinding` | `code`, `message`, `severity`, `subject_ids` |
| `ScoringConfig` | `evaluator_rules`, `fail_fast_on_critical_failure` |
| `ScoringContext` | `scoring_input`, `derived`, `include_details` |
| `ScoringContextFactory` | class/interface/registry | `()` | Single extension point for preparing shared evaluator data. |
| `ScoringResult` | `total_score`, `passed_critical_checks`, `stopped_early`, `stop_reason`, `evaluator_results` |
| `SpatialDistributionDetails` | `floor_width`, `floor_length`, `points`, `sample_count_per_axis`, `nearest_distances`, `ideal_point_distance`, `theoretical_coverage_gap`, `gap_zero_score_ratio` |
| `SpatialDistributionEvaluator` | class/interface/registry | `()` | Scores anti-clumping and whole-floor point coverage. |
| `SpatialDistributionPointDetails` | `point_id`, `source_room_id`, `room_name`, `room_type`, `hint_index`, `x`, `y` |
| `ZONE_SUITABILITY_KEY` | constant/type alias | `'zone_suitability'` | Documented in the corresponding feature/shared section. |
| `ZoneSuitabilityConfig` | `zone_count_per_axis`, `falloff_multiplier`, `valid_zones` |
| `ZoneSuitabilityDetails` | `floor_width`, `floor_length`, `zone_count_per_axis`, `falloff_multiplier`, `rules`, `points` |
| `ZoneSuitabilityEvaluator` | class/interface/registry | `()` | Scores whether selected room types occupy preferred floor regions. |
| `ZoneSuitabilityPointDetails` | `point_id`, `source_room_id`, `room_name`, `room_type`, `hint_index`, `x`, `y`, `preferred_cells`, `distance_to_zone`, `score`, `inside_preferred_zone` |
| `ZoneSuitabilityRuleDetails` | `room_type`, `preferred_cells` |
| `create_default_config` | `zone_suitability_config` |
| `create_default_registry` | no arguments |
| `decode_scoring_config` | `document` |
| `evaluate_candidate` | `scoring_input`, `registry`, `config`, `context_factory`, `include_details` |

## API Compatibility

This document targets the current repository source tree, including entries listed as `Unreleased` in `CHANGELOG.md`. Package-wide release/version rules and the current metadata state are documented in [API_GUIDE.md](../API_GUIDE.md#api-versioning-and-compatibility).

| Export | Contract |
|---|---|
| `CandidateScoringDetails` | `findings`, `evaluator_results` |
| `CandidateScoringRequest` | `specification`, `candidate`, `hallway_classifications`, `final_circulation` |
| `ClearanceCorridorDetails` | `rule_index`, `point_id`, `source_room_id`, `room_name`, `room_type`, `hint_x`, `hint_y`, `direction`, `bounds`, `blocker_point_ids`, `blocker_room_ids`, `is_clear`, `selected_for_score` |
| `EvaluatorScoreSummary` | `evaluator_key`, `category`, `status`, `raw_score`, `configured_weight`, `normalized_weight`, `contribution`, `threshold`, `passed_threshold` |
| `validate_scoring_config` | `config`, `registry` |
