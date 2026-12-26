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
    CandidateScoringInput,
    create_default_config,
    create_default_registry,
    evaluate_candidate,
)

from fpg_core.candidate_circulation import (
    CandidateCirculationConfig, CandidateCirculationInput, RoutingCostProfile,
    refine_candidate_circulation,
)

circulation = refine_candidate_circulation(CandidateCirculationInput(
    example_candidate,
    CandidateCirculationConfig(
        costs=RoutingCostProfile(2.0, 0.75, 0.35, 1.5, 8.0),
        route_rules=(example_route_rule,),
        always_traversable_room_types=(RoomType.HALLWAY,),
    ),
)).result
result = evaluate_candidate(
    CandidateScoringInput(example_specification, circulation.candidate,
                          circulation.hallway_classifications, circulation.final_circulation),
    registry=create_default_registry(),
    config=create_default_config(),
)
if result.passed_critical_checks:
    ranking_score = result.total_score
```

## Important behavioral notes

Pass `final_circulation` from the circulation result into `CandidateScoringInput`
for circulation scoring; without it that evaluator is not applicable. Candidate
scoring returns `ScoringResult` directly, not a `FeatureExecution`.


## Warnings / diagnostics

Candidate Scoring communicates non-fatal observations through structured `ScoreFinding` values. `FindingSeverity` values are `info`, `warning`, and `error`. `ScoringResult.findings` contains manager-level findings, while evaluator execution results may contain evaluator findings. In ``include_details=True``, evaluator `metrics` and `details` payloads may be populated; in ``include_details=False`` those diagnostic payloads are intentionally stripped/empty while normal scores/findings remain consumer-visible as documented. Candidate Scoring is the current execution-envelope exception: it returns `ScoringResult` directly rather than `FeatureExecution`.

## Public Export Inventory

### `fpg_core.candidate_scoring` exports (45)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `CandidateEvaluator` | class/interface/registry | `()` | Contract implemented by every candidate-scoring evaluator. |
| `CandidateScoreManager` | class/interface/registry | `(registry: 'EvaluatorRegistry', config: 'ScoringConfig', context_factory: 'ScoringContextFactory \| None' = None) -> 'None'` | Runs configured evaluator stages and calculates the final score. |
| `CandidateScoringInput` | dataclass/contract | `(specification: 'FloorPlanGenerationSpec', candidate: 'CandidateMap', hallway_classifications: 'tuple[HallwayClassification, ...]' = (), final_circulation: 'FinalCirculation | None' = None) -> None` | One generation specification, candidate, and optional hallway tags. |
| `ClearanceCorridorBounds` | dataclass/contract | `(min_x: 'float', min_y: 'float', max_x: 'float', max_y: 'float') -> None` | Axis-aligned no-hint-point corridor bounds in project units. |
| `ClearanceCorridorDebug` | dataclass/contract | `(rule_index: 'int', point_id: 'str', source_room_id: 'str', room_name: 'str', room_type: 'RoomType', hint_x: 'float', hint_y: 'float', direction: 'LandSide', bounds: 'ClearanceCorridorBounds', blocker_point_ids: 'tuple[str, ...]', blocker_room_ids: 'tuple[str, ...]', is_clear: 'bool', selected_for_score: 'bool') -> None` | Point-level exterior-clearance geometry collected in `include_details=True` mode. |
| `DEFAULT_VALID_ZONES` | constant/type alias | `mappingproxy instance` | Documented in the corresponding feature/shared section. |
| `CIRCULATION_QUALITY_KEY` | constant/type alias | `'circulation_quality'` | Final circulation evaluator key. |
| `FUNCTIONAL_GROUP_PURITY_KEY` | constant/type alias | `'functional_group_purity'` | Group purity evaluator key. |
| `CirculationQualityEvaluator` | class/interface/registry | `()` | Scores final routes and traffic separation. |
| `FunctionalGroupPurityEvaluator` | class/interface/registry | `()` | Scores functional group purity. |
| `EXTERIOR_CLEARANCE_KEY` | constant/type alias | `'exterior_clearance'` | Documented in the corresponding feature/shared section. |
| `EvaluationStatus` | enum | `COMPLETED='completed'; NOT_APPLICABLE='not_applicable'; SKIPPED='skipped'; ERROR='error'` | Execution state of one evaluator. |
| `EvaluatorCategory` | enum | `CRITICAL='critical'; QUALITY='quality'` | Determines how an evaluator participates in the scoring pipeline. |
| `EvaluatorExecutionError` | exception | `constructor has no separately inspectable signature` | Raised when an evaluator fails to execute successfully. |
| `EvaluatorExecutionResult` | dataclass/contract | `(evaluator_key: 'EvaluatorKey', category: 'EvaluatorCategory', status: 'EvaluationStatus', raw_score: 'float \| None', configured_weight: 'float', normalized_weight: 'float', contribution: 'float', threshold: 'float \| None' = None, passed_threshold: 'bool \| None' = None, findings: 'tuple[ScoreFinding, ...]' = (), metrics: 'Mapping[str, float]' = <factory>, details: 'object \| None' = None) -> None` | Manager-owned view of one evaluator's execution and contribution. |
| `EvaluatorKey` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `EvaluatorRegistry` | class/interface/registry | `(evaluators: 'Iterable[CandidateEvaluator]' = ()) -> 'None'` | Maps stable evaluator keys to evaluator implementations. |
| `EvaluatorResult` | dataclass/contract | `(evaluator_key: 'EvaluatorKey', status: 'EvaluationStatus', score: 'float \| None', findings: 'tuple[ScoreFinding, ...]' = (), metrics: 'Mapping[str, float]' = <factory>, details: 'object \| None' = None) -> None` | Standard result returned by every concrete evaluator. |
| `EvaluatorRule` | dataclass/contract | `(key: 'EvaluatorKey', category: 'EvaluatorCategory', enabled: 'bool' = True, order: 'int' = 0, weight: 'float' = 1.0, minimum_score: 'float \| None' = None, settings: 'Mapping[str, Any]' = <factory>) -> None` | Manager-owned configuration for one registered evaluator. |
| `ExteriorClearanceDetails` | dataclass/contract | `(floor_width: 'float', floor_length: 'float', rule_evaluations: 'tuple[ExteriorClearanceRuleEvaluation, ...]', corridors: 'tuple[ClearanceCorridorDebug, ...]') -> None` | Exterior-clearance scoring and R&D data collected in `include_details=True` mode. |
| `ExteriorClearanceEvaluator` | class/interface/registry | `()` | Scores directional no-hint-point corridors from hints to the boundary. |
| `ExteriorClearanceRoomEvaluation` | dataclass/contract | `(source_room_id: 'str', room_name: 'str', room_type: 'RoomType', point_ids: 'tuple[str, ...]', clear_point_ids: 'tuple[str, ...]', qualifies: 'bool', selected_for_score: 'bool') -> None` | Room-level result after combining all hints for one source room. |
| `ExteriorClearanceRule` | dataclass/contract | `(room_types: 'tuple[RoomType, ...]', required_clear_room_count: 'int', clearance_width: 'float', direction: 'LandSide') -> None` | One global-direction clearance requirement for selected room types. |
| `ExteriorClearanceRuleEvaluation` | dataclass/contract | `(rule_index: 'int', room_types: 'tuple[RoomType, ...]', required_clear_room_count: 'int', clearance_width: 'float', direction: 'LandSide', applicable: 'bool', eligible_room_count: 'int', clear_room_count: 'int', score: 'float \| None', room_evaluations: 'tuple[ExteriorClearanceRoomEvaluation, ...]') -> None` | Detailed score calculation for one configured clearance rule. |
| `FindingSeverity` | enum | `INFO='info'; WARNING='warning'; ERROR='error'` | Documented in the corresponding feature/shared section. |
| `SPATIAL_OCCUPANCY_KEY` | constant/type alias | `'spatial_occupancy'` | Key for continuous footprint occupancy scoring. |
| `SpatialOccupancyEvaluator` | class/interface/registry | `()` | Scores footprint overlap and overflow. |
| `SPATIAL_DISTRIBUTION_KEY` | constant/type alias | `'spatial_distribution'` | Documented in the corresponding feature/shared section. |
| `ScoreFinding` | dataclass/contract | `(code: 'str', message: 'str', severity: 'FindingSeverity' = <FindingSeverity.INFO: 'info'>, subject_ids: 'tuple[str, ...]' = ()) -> None` | Structured explanation emitted by an evaluator or the manager. |
| `ScoringConfig` | dataclass/contract | `(evaluator_rules: 'tuple[EvaluatorRule, ...]', fail_fast_on_critical_failure: 'bool' = True) -> None` | Configuration for the complete evaluator pipeline. |
| `ScoringContext` | dataclass/contract | `(scoring_input: 'CandidateScoringInput', derived: 'Mapping[str, Any]' = <factory>, include_details: 'bool' = False) -> None` | Read-only data shared with evaluators. |
| `ScoringContextFactory` | class/interface/registry | `()` | Single extension point for preparing shared evaluator data. |
| `ScoringResult` | dataclass/contract | `(total_score: 'float', passed_critical_checks: 'bool', stopped_early: 'bool', stop_reason: 'str \| None', evaluator_results: 'tuple[EvaluatorExecutionResult, ...]', findings: 'tuple[ScoreFinding, ...]' = ()) -> None` | Complete score-manager output for one candidate. |
| `SpatialDistributionDetails` | dataclass/contract | `(floor_width: 'float', floor_length: 'float', points: 'tuple[SpatialDistributionPointDetails, ...]', sample_count_per_axis: 'int', nearest_distances: 'tuple[tuple[float, ...], ...]', ideal_point_distance: 'float', theoretical_coverage_gap: 'float', gap_zero_score_ratio: 'float') -> None` | Spatial-distribution scoring and R&D data collected in `include_details=True` mode. |
| `SpatialDistributionEvaluator` | class/interface/registry | `()` | Scores anti-clumping and whole-floor point coverage. |
| `SpatialDistributionPointDetails` | dataclass/contract | `(point_id: 'str', source_room_id: 'str', room_name: 'str', room_type: 'RoomType', hint_index: 'int', x: 'float', y: 'float') -> None` | `include_details=True`-only candidate point used by spatial-distribution scoring. |
| `ZONE_SUITABILITY_KEY` | constant/type alias | `'zone_suitability'` | Documented in the corresponding feature/shared section. |
| `ZoneSuitabilityConfig` | dataclass/contract | `(zone_count_per_axis: 'int' = 3, falloff_multiplier: 'float' = 1.5, valid_zones: 'Mapping[RoomType, tuple[tuple[int, int], ...]]' = <factory>) -> None` | Typed caller configuration for zone-suitability scoring. |
| `ZoneSuitabilityDetails` | dataclass/contract | `(floor_width: 'float', floor_length: 'float', zone_count_per_axis: 'int', falloff_multiplier: 'float', rules: 'tuple[ZoneSuitabilityRuleDetails, ...]', points: 'tuple[ZoneSuitabilityPointDetails, ...]') -> None` | Zone-suitability scoring and R&D data collected in `include_details=True` mode. |
| `ZoneSuitabilityEvaluator` | class/interface/registry | `()` | Scores whether selected room types occupy preferred floor regions. |
| `ZoneSuitabilityPointDetails` | dataclass/contract | `(point_id: 'str', source_room_id: 'str', room_name: 'str', room_type: 'RoomType', hint_index: 'int', x: 'float', y: 'float', preferred_cells: 'tuple[tuple[int, int], ...]', distance_to_zone: 'float', score: 'float', inside_preferred_zone: 'bool') -> None` | `include_details=True`-only score calculation for one zone-scored candidate point. |
| `ZoneSuitabilityRuleDetails` | dataclass/contract | `(room_type: 'RoomType', preferred_cells: 'tuple[tuple[int, int], ...]') -> None` | `include_details=True`-only normalized preferred cells for one room type. |
| `create_default_config` | function | `create_default_config(*, zone_suitability_config: 'ZoneSuitabilityConfig \| None' = None) -> 'ScoringConfig'` | Create baseline scoring rules with optional caller-defined zone rules. |
| `create_default_registry` | function | `create_default_registry() -> 'EvaluatorRegistry'` | Documented in the corresponding feature/shared section. |
| `evaluate_candidate` | function | `evaluate_candidate(scoring_input: 'CandidateScoringInput', *, registry: 'EvaluatorRegistry', config: 'ScoringConfig', context_factory: 'ScoringContextFactory \| None' = None, include_details: 'bool' = False) -> 'ScoringResult'` | Public one-shot API for candidate scoring. |

## API Compatibility

This document targets the current repository source tree, including entries listed as `Unreleased` in `CHANGELOG.md`. Package-wide release/version rules and the current metadata state are documented in [API_GUIDE.md](../API_GUIDE.md#api-versioning-and-compatibility).
