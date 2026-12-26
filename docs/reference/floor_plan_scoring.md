# Floor Plan Scoring

> **Consumer documentation.** Package-wide conventions, execution envelopes, units, and versioning are in the [consumer guide](../API_GUIDE.md); shared domain contracts are in [shared contracts](shared_contracts.md). Implementation rationale is maintained in the internal architecture and feature notes. Examples that reference `example_*` values use the [reusable example fixtures](../API_GUIDE.md#reusable-example-fixtures).

## Purpose

Scores completed room geometry against its generation specification and returns a
0..100 quality score plus structured findings. Critical geometry checks remain hard
gates. The default functional scoring uses room-size consistency, room relationship
quality, living-room balance and bedroom quality.

Physical measurements are supplied by [Geometry Analysis](geometry_analysis.md); scoring retains specification validation, tolerances, evaluation and diagnostic payloads. Proximity uses boundary distance, while clustering uses centroid distance.

## Public API

```python
score_floor_plan(
    scoring_input: FloorPlanScoringInput,
    *,
    registry: EvaluatorRegistry | None = None,
    include_details: bool = False,
) -> FloorPlanScoringExecution

create_default_config() -> FloorPlanScoringConfig
create_default_registry() -> EvaluatorRegistry
validate_scoring_input(floor_plan: FloorPlan, specification: FloorPlanGenerationSpec) -> None
validate_scoring_config(config: FloorPlanScoringConfig) -> None
diagnose_skipped_evaluators(
    scoring_input: FloorPlanScoringInput,
    official: FloorPlanScoringExecution,
    *,
    registry: EvaluatorRegistry | None = None,
) -> tuple[EvaluatorDiagnostic, ...]

# Compatibility names:
create_default_profile() -> ScoringProfile
```

`ScoringProfile` is an alias of `FloorPlanScoringConfig`.
`DEFAULT_SCORING_PROFILE` is the same object as
`DEFAULT_FLOOR_PLAN_SCORING_CONFIG`.

## Inputs

```python
FloorPlanScoringInput(
    floor_plan: FloorPlan,
    specification: FloorPlanGenerationSpec,
    config: FloorPlanScoringConfig,
)
```

The specification is required because evaluators use room IDs, relations, and room
size ranges. The room-size-consistency feasibility adjustment reads `RoomSizeSpec.min_area`
and `max_area` directly from this specification; consumers do not supply a second copy
of those ranges.

`validate_scoring_input` uses the scoring input contract to check coordinates,
specification ranges, room identities, relationships and redirects. Overlap,
invalid topology and boundary violations can pass this structural check and be
reported by evaluators. `validate_scoring_config` checks groups, thresholds,
weights and rules against the built-in registry without scoring a plan.

## Configuration

```python
ScoringGroupRule(
    key: GroupKey,
    enabled: bool = True,
    order: int = 0,
    weight: float = 1.0,
)

EvaluatorRule(
    key: EvaluatorKey,
    group_key: GroupKey,
    settings: object,
    enabled: bool = True,
    order: int = 0,
    weight: float = 1.0,
    minimum_score: float | None = None,
)

FloorPlanScoringConfig(
    groups: tuple[ScoringGroupRule, ...],
    evaluators: tuple[EvaluatorRule, ...],
    critical_gates_only: bool = False,
)
```

An enabled critical evaluator requires a `minimum_score` in `0..100`; non-critical
evaluators must not define one. Enabled group/evaluator weights must be finite and
positive. Keys must be unique, each enabled group must have an enabled evaluator, and
one enabled `critical` group acts as the gate before later groups.

Built-in group keys are `critical`, `functional`, `aesthetic`, and `extra`.

## Architectural and functional quality

The default configuration preserves the enabled state and weights from the authored
generation document, including architectural traffic and private-zone quality.
Consumer-authored configurations can supply their own quality weights and thresholds.
Set `critical_gates_only=True` to allocate no
points to the critical group: failure returns zero and skips the quality
groups; success allocates the full score to applicable quality evaluators.

| Evaluator key | Settings | Measurement |
| --- | --- | --- |
| `exterior_shape_quality` | `ExteriorShapeQualitySettings` | Gradual recess severity, local step clusters, size-normalized exterior turns, and perimeter excess relative to an equal-area rectangle of the bounding aspect. |
| `room_size_quality` | `RoomSizeQualitySettings` | Area compliance and existing feasibility-aware relative-size rules in one evaluator; merged hallway area is not compared with a single original specification. |
| `architectural_room_relationship_quality` | `ArchitecturalRelationshipSettings` | Existing proximity and clustering rules scaled by residential footprint span. |
| `architectural_floor_traffic_quality` | `ArchitecturalTrafficSettings` | Clearance-aware routes and detours with optional unrelated private-room transit weighting. `complete_bedroom_routes=True` evaluates all living/bedroom pairs and unique bedroom pairs; bedroom/bathroom trips use the nearest normal bathroom and omit en-suite bedrooms. Optional hallway utilization uses the combined selected traffic and enabled privacy paths, weighted by distinct physical hallway area. `include_details=True` provides route sub-scores, hallway use, coverage and a bounded sparse heatmap. |
| `private_zone_quality` | `PrivateZoneQualitySettings` | Independent privacy-first paths for every unique bedroom pair and each non-en-suite bedroom's best reachable normal bathroom. Average equal-weight trip scores, charging distinct intermediate rooms once; hallway 0, dining 15, living 30, other 35, veranda 100. Unreachable trips score zero; no eligible trips are not applicable. |
| `living_space_quality` | `LivingSpaceQualitySettings` | Two-sided residential living share with optional hallway-to-living area ratio. Default settings preserve the legacy score. |
| `exterior_exposure_compliance` | `ExteriorExposureComplianceSettings` | Binary critical gate: kitchen or hallway rear exposure, continuous exterior exposure for every bedroom/kitchen/bathroom/attached bathroom, no outward-visible front-facing bathroom wall (including recessed walls). |
| `room_placement_quality` | `RoomPlacementQualitySettings` | Weighted kitchen rear position, dining exterior exposure, and bathroom front setback. Measurements use the actual occupied footprint and normalize applicable weights. |

The settings compose the existing relative-size, relationship and route
settings rather than duplicating those contracts. Traffic coverage is a
geometric approximation of preset trips, not occupancy or furniture
simulation. Exterior quality is a heuristic, not a style or regulatory
determination. No evaluator mutates the plan or imports the solver/repair
policy. All thresholds are configurable in project units or dimensionless
ratios. See the configuration tables below for the built-in profiles and the fields
available to custom configurations.

## Natural ventilation evaluator

`natural_ventilation` is registered as an independent functional evaluator, but
it is not present in `DEFAULT_FLOOR_PLAN_SCORING_CONFIG` and is not run by the
ordinary generation or scoring defaults. Registering it makes it available to
custom profiles and direct evaluator calls; it does not change existing score
allocations or gates.

The evaluator runs the standalone eight-direction physical analysis once, then
scores its age-based equivalent ACH results. Physical airflow and source tracing
remain owned by [Natural Ventilation](floor_plan_ventilation.md); architectural
targets and score weights are owned by `NaturalVentilationScoringConfig`.
Consumers can rescore an existing physical analysis without running pressure
solving again:

```python
from fpg_core.floor_plan_scoring import score_natural_ventilation_analysis

evaluation = score_natural_ventilation_analysis(ventilation_analysis)
```

To call the registered evaluator directly, build the usual `ScoringContext` from
the finalized plan and generation specification, then call
`create_default_registry().get(NATURAL_VENTILATION_KEY).evaluate(context,
NaturalVentilationEvaluatorSettings())`. This uses the standard
`FloorPlanEvaluator` contract and returns an `EvaluatorResult`; `include_details=True` scoring
retains the typed `NaturalVentilationEvaluation` in its visualization payload.

The default eligible room rules are:

| Room type | Target age-based ACH | Importance |
| --- | ---: | ---: |
| Bedroom | 4.0 | 1.5 |
| Living room | 4.0 | 1.5 |
| Dining room | 3.0 | 1.0 |
| Kitchen | 6.0 | 1.2 |
| Bathroom | 6.0 | 1.0 |
| Attached bathroom | 6.0 | 1.0 |

Hallways, verandas, and garages are explicitly ineligible for direct scoring.
They remain in the physical network and can affect airflow and source tracing
for eligible rooms. All canonical room types have one explicit scoring rule;
excluded types have no artificial target or zero score.

Each direction scores `100 * min(1, age_based_ach / target_age_based_ach)`.
Stagnant renewal is a valid zero. The default reliability threshold is 80% of
the room target; reliability is 100 times the configured weight of directions
meeting that threshold. A room score is 60% weighted mean directional score,
25% worst-direction score, and 15% reliability. The floor-plan score is 75% of
the room-importance-weighted mean plus 25% of the weakest eligible room. Ties
for weakest room use canonical room ID order. These weights and thresholds are
configurable and validated to sum to one where applicable.

Directional room details retain target, age-based ACH, score, threshold result,
physical status, and the associated physical room metrics. Room and floor-plan
details retain weighted components, extrema, source attribution diagnostics,
findings, configuration, and the physical analysis. Source attribution is
diagnostic only and never changes a score. Findings report insufficient renewal,
direction-dependent results, consistently stagnant rooms, upstream source paths,
single-opening model limitations, and physical/numerical diagnostics.

If a required direction or eligible-room age-based ACH is unavailable, the
evaluation detail status is `INCOMPLETE`, the standard evaluator result is
`NOT_APPLICABLE` with an error finding, and no overall numeric score is returned.
Successfully calculated directional details remain available. A valid stagnant
direction scores zero; an unavailable value is never replaced with zero. If no
room is eligible, the evaluator is explicitly not applicable. These default
targets are provisional evaluation assumptions, not regulatory ventilation
requirements or calibrated health criteria.

`NaturalVentilationEvaluatorSettings` keeps the ventilation and pressure-solver
configuration separate from architectural scoring settings. Defaults are a
0.80 reliability threshold, room component weights `0.60 / 0.25 / 0.15`,
floor-plan component weights `0.75 / 0.25`, an insufficient-renewal finding
threshold of 80 score points, and an upstream-source finding threshold of 0.25
fraction. Each threshold and weight group is configurable.

## Room-size consistency

The public evaluator key is:

```python
ROOM_SIZE_CONSISTENCY_KEY = EvaluatorKey("room_size_consistency")
```

Public aggregation values:

```python
RoomAreaAggregation.MIN  # "min"
RoomAreaAggregation.AVERAGE  # "average"
RoomAreaAggregation.MAX  # "max"
RoomAreaAggregation.TOTAL  # "total"
```

Cross-type relation rule:

```python
RoomSizeRelationRule(
    reference_type: RoomType,
    compared_type: RoomType,
    min_ratio: float | None = None,
    max_ratio: float | None = None,
    reference_aggregation: RoomAreaAggregation = RoomAreaAggregation.MAX,
    compared_aggregation: RoomAreaAggregation = RoomAreaAggregation.MAX,
    weight: float = 1.0,
    full_penalty_ratio_delta: float | None = None,
)
```

The evaluated ratio is:

```text
compared area / reference area
```

`reference_type` and `compared_type` must differ. At least one of `min_ratio` or
`max_ratio` is required. Configured ratios and rule weight must be positive; when both
bounds are present, `min_ratio <= max_ratio`. A rule-specific
`full_penalty_ratio_delta`, when supplied, must be positive.

Same-type consistency rule:

```python
RoomTypeConsistencyRule(
    room_type: RoomType,
    maximum_spread_ratio: float,
    weight: float = 1.0,
    full_penalty_ratio_delta: float | None = None,
)
```

`maximum_spread_ratio` is:

```text
largest room area / smallest room area - 1
```

It must be non-negative. Weight and any rule-specific full-penalty delta must be
positive.

Evaluator settings:

```python
RoomSizeConsistencySettings(
    relation_rules: tuple[RoomSizeRelationRule, ...] = (),
    consistency_rules: tuple[RoomTypeConsistencyRule, ...] = (),
    default_full_penalty_ratio_delta: float = 0.5,
)
```

At least one relation or consistency rule is required. Relation `(reference_type,
compared_type)` pairs must be unique; same-type consistency rules may define each room
type only once. `default_full_penalty_ratio_delta` must be positive.

### Feasibility adjustment

The evaluator does not penalize a configured ratio that the generation specification
makes impossible. It derives a feasible ratio range from the matching room specs'
`min_area` and `max_area` values and relaxes an impossible configured bound to the
nearest feasible threshold for that project.

Example:

```text
Living:  200..250
Kitchen: 220..260
Configured kitchen/living max ratio: 0.80
Best feasible ratio: 220 / 250 = 0.88
Effective max ratio: 0.88
```

The configured preference remains unchanged in the config; only scoring uses the
effective threshold. The same principle applies to a same-type spread rule when the
room-size ranges themselves force a minimum spread.

### Penalty behavior

Violations are gradual. Once the violation exceeds the effective boundary,
`full_penalty_ratio_delta` controls how much further ratio deviation produces a zero
rule score. If the individual rule leaves it `None`,
`default_full_penalty_ratio_delta` is used. Applicable rules are combined by their
individual `weight` values.

### Exact default room-size rules

The default scoring configuration uses the same 12 upper-bound relationships as
[the solver](floor_plan_solver.md#room-size-relationships), each with maximum
ratio `1.0`. Bathrooms and attached bathrooms are compared with bedrooms, living
rooms, dining rooms, kitchens, and garages; bedrooms and kitchens are compared
with living rooms. Each rule compares the largest compared room with the smallest
reference room. The separate bedroom consistency rule permits a maximum spread
ratio of `0.25`; the default full-penalty ratio delta is `0.50`.

The evaluator and solver use independent configurations and different penalty
calculations. The scorer also adjusts impossible thresholds using the supplied
room specifications; sharing default values does not guarantee identical scores
or automatically synchronize custom rules.

## Exact default scoring config

`DEFAULT_FLOOR_PLAN_SCORING_CONFIG` / `create_default_config()` contains two groups:

```text
critical   order=10, weight=1.0
functional order=20, weight=1.0
```

Critical evaluators, all requiring score `100`:

| Evaluator | Order | Exact settings |
|---|---:|---|
| `geometry_integrity` | 10 | tolerance `1e-6` |
| `enclosed_voids` | 30 | area tolerance `1e-6` |
| `inward_recess` | 40 | maximum depth-to-width ratio `1.0`, minimum width `10` project units, maximum levels and branches `1`, tolerance `1e-6` |

Functional evaluators:

| Evaluator | Order | Weight | Exact settings |
|---|---:|---:|---|
| `room_size_consistency` | 10 | `2.0` | exact rules listed above |
| `room_relationship_quality` | 20 | `1.0` | four configurable distance rules |
| `floor_traffic_quality` | 25 | `1.0` | clearance `3`, distance and detour weights `0.8` and `0.2` |
| `living_room_balance` | 30 | `1.0` | maximum excess ratio `2.0` |
| `bedroom_quality` | 40 | `1.0` | area compliance weight `3.0`, consistency weight `1.0`, full spread penalty ratio `0.5`, maximum spread penalty `40.0` |

Living-room balance penalizes combined living area exceeding the combined area of
other rooms. Bedroom quality scores bedroom area compliance and area spread.
Both are non-critical, and are not applicable when their room type is absent.
Bedroom spread is also evaluated by room-size consistency, so it can affect both
scores. Saved consumer profiles receive these rules in revision 6.

## Floor Traffic Quality

`FloorTrafficQualitySettings` accepts `route_rules`, `walking_clearance` (a footprint radius), `ideal_detour_ratio`, `zero_score_detour_ratio`, `distance_weight`, and `detour_weight`. Each `FloorTrafficRule` specifies an ID, source and target `RoomType`, preferred maximum and zero-score walking distances, weight and enabled state. Defaults, in project units at 10 units per metre, are living to bedroom 80/160, bedroom to kitchen 100/200, bedroom to bathroom 50/100, kitchen to dining 50/100, and living to dining 50/100. The default clearance radius is 3; ideal and zero detour ratios are 1.3 and 2.5.

Walking routes can pass through doors connecting two rooms when their purpose is room connection, cased opening, or main entrance, subject to the configured clearance. Exterior entrances connected to only one room do not connect rooms for routing.

Rules require unique nonempty IDs, positive weight and a zero-score distance above the nonnegative preferred distance. Clearance must be positive, detour ratios must satisfy `1 <= ideal < zero`, and nonnegative contribution weights must have a positive sum. Each source selects the nearest reachable eligible target. Attached bathrooms are eligible only for their owning bedroom. Missing room types make a rule inapplicable; unreachable eligible routes score zero. Distance and detour scores are 100 at or below their ideal threshold, zero at or above their zero threshold, and linear between them. Their weighted average defaults to 80% distance and 20% detour; route scores are averaged per rule and applicable rules are weight-normalized. `include_details=True` reports paths, endpoints, distances, detours and reasons; `include_details=False` omits the visualization payload. The calculation ignores furniture, and its visibility graph has quadratic edge cost. Input openings must have valid room references and wall geometry. Missing doors do not connect rooms.

## Room Relationship Quality

The functional `RoomRelationshipQualityEvaluator` scores practical room
positioning independently of generation constraints. Final scoring leaves
required adjacency enforcement to the solver because it measures the quality of
completed geometry. Room Relationship Quality belongs in the functional group
and cannot act as a critical scoring gate.

`RoomRelationshipQualitySettings` takes two tuples, `proximity_rules` and
`clustering_rules`, both empty when constructed without arguments. The default
scoring configuration supplies the four rules below. Each rule takes a nonblank
`rule_id` unique across both tuples, `enabled` (default `True`),
`preferred_maximum_distance`, `zero_score_distance` and `weight` (default
`1.0`). Distances and weights must be finite. The preferred distance must be
nonnegative, the zero-score distance must exceed it, and the weight must be
positive. Settings raise `ScoringConfigurationError` on invalid values.

- `RoomProximityRule` takes canonical `RoomType` members `source_type` and
  `target_type`. Each source is scored against its nearest eligible target
  using minimum Euclidean distance between room boundaries. Self-comparisons
  are excluded. A shared edge or corner has zero distance. The rule averages
  the source scores and is inapplicable if there are no eligible pairs.
- `RoomClusteringRule` takes a nonempty `room_types` tuple of canonical
  `RoomType` members. The longest Euclidean distance between any pair of
  participating room centroids determines the score. Room dimensions can
  influence this measurement. The rule requires every configured type to be
  present and at least two participating rooms.

Scores are 100 at or below the preferred maximum and 0 at or above the zero-score
distance. Between these thresholds the score decreases linearly. The evaluator
uses a weighted average of applicable enabled rules and returns
`NOT_APPLICABLE` if none apply. The manager handles evaluator and group
weighting. Spatial proximity alone cannot establish physical accessibility.

These thresholds are experimental defaults. Values below use project units
(10 units per metre at the default scale).

| Rule ID | Room selection | Preferred maximum | Zero-score distance | Weight |
| --- | --- | ---: | ---: | ---: |
| `kitchen_dining` | Kitchen → dining room | 5 | 30 | 1.0 |
| `living_dining` | Living room → dining room | 5 | 30 | 1.0 |
| `communal` | Living room, dining room and kitchen | 60 | 120 | 0.5 |
| `bedrooms` | All bedrooms | 50 | 100 | 1.0 |

Consumers persisting profiles must update them to the current typed configuration contract; Core does not automatically migrate saved consumer data.

## Inward recesses

`InwardRecessSettings(max_depth_to_width_ratio=1.0, minimum_width=10.0,
max_recess_levels=1, tolerance=1e-6)` applies to the rectilinear union of the
rooms. The ratio and minimum width must be finite and positive, the level limit
a positive integer, and the numerical tolerance finite and nonnegative. There
is no minimum or maximum depth.

Horizontal and vertical sweeps measure connected empty space bounded on both
transverse sides and fed by a single exterior entrance. An ordinary L corner
has no such space, a through gap has more than one opening, and interior rings
are handled by `enclosed_voids`. A perpendicular sweep can measure a contained
blind arm as an additional section of the larger recess. The arm keeps its own
direction, width and depth.

Overall depth is the farthest inward distance from the entrance along the
sweep axis, and overall width is the entrance length. A section spans successive
slices of the same width along one path. Its depth is its span along that axis,
and its width is the transverse passage width. Both the overall region and its
sections fail when width is below `minimum_width - tolerance` or when
`depth - max_depth_to_width_ratio * width > tolerance`, in project units. A
5-unit-wide, 4-unit-deep recess fails for width; a 10-unit-wide, 3-unit-deep
recess passes; and a 10-unit-wide, 11-unit-deep recess fails the ratio rule.
Ten project units equal one metre.

The entrance section is level 1. A strict inward contraction or a split
increments the level along the connected path. A widening can start another
section at the same level. At a merge the section inherits the highest incoming
level, including any contraction on that connection. A section may also start
where a blind arm turns back. Geometry subdivisions alone do not increment
levels. Branch count starts at 1 and adds one for every outgoing arm beyond
the first at each split within a sweep. A contained perpendicular view inherits
the level at its entrance and can add deeper sections. Its branch count is
compared with the primary sweep count, and the larger count is used so that
one fork cannot be counted twice. The same configuration limit applies
independently to maximum nesting level and branch count within each recess.

A violation scores 0, and a passing result scores 100. Findings report
`INWARD_RECESS_WIDTH_BELOW_MINIMUM`, `INWARD_RECESS_DEPTH_TO_WIDTH_EXCEEDED`,
`INWARD_RECESS_TOO_MANY_LEVELS`, or
`INWARD_RECESS_TOO_MANY_BRANCHES`. They include contributing physical room IDs
and measurements, indexed to the recess and, where applicable, its section.

The `include_details=True` `InwardRecessVisualizationData` includes the applied settings and each
recess's entrance line, inward axis vector, branch count, region, and sections.
Width, minimum width, depth, area, ratio, level, direction, parent section indices, and violation codes are
available on the region and sections. Indices start at zero. Each polygon is
represented by closed rings in plan coordinates, exterior first and any holes
afterward. Room contacts give line coordinates and shared lengths for each
physical room touching the boundary. Geometry is in project units and area is in
square project units. Section `entrances` expose the opening or connections to
predecessor cells as line coordinate sequences. Section `violation_codes` include
all measured violations, including ones reported once at the recess level in
official findings.

## Recommended values

Use `create_default_config()` as the canonical baseline. The three critical checks are
strict 100-point gates. The default functional allocation gives
`room_size_consistency` twice the configured weight of each other functional evaluator before
normalization. Treat the built-in room-size ratios as package preferences that can be
replaced by project-specific values.

## Outputs

```python
FloorPlanScoringResult(
    total_score: float,
    passed_critical: bool,
    critical_failure: ScoreFinding | None,
)

FloorPlanScoringDetails(
    group_results: tuple[ScoringGroupResult, ...],
    evaluator_results: tuple[EvaluatorExecutionResult, ...],
    findings: tuple[ScoreFinding, ...] = (),
)
```

`FloorPlanScoringExecution` is
`FeatureExecution[FloorPlanScoringResult, FloorPlanScoringDetails]`.
`details=None` in `include_details=False`. `include_details=True` details include group results, evaluator raw and
normalized contributions, thresholds, findings, metrics, and optional visualization
payloads.

For `room_size_consistency`, `include_details=True` metrics/findings expose configured, feasible,
effective, actual, and violation ratios/spreads where applicable.

### `include_details=True` visualization payloads

Each evaluator owns its payload. Payloads may be absent for skipped or inapplicable
evaluations. Built-in payloads include successful measurements where available.
Coordinates and lengths use project units. Areas use square project units.
Geometry objects use GeoJSON geometry structure with project coordinates.

| Evaluator | Payload |
| --- | --- |
| `geometry_integrity` | Tolerance and `findings`, an array of geometry lists aligned with the evaluator findings. Entries contain affected polygons, diagonal segments, overlap intersections or regions outside the boundary. An entry can be empty when its geometry operation failed. |
| `enclosed_voids` | Area tolerance and each void's ring, area and `affects_score` flag. The `enclosed_void_area` metric sums voids exceeding tolerance. |
| `inward_recess` | Settings, recess regions, sections, entrances and room contacts as described above. |
| `room_size_consistency` | Measured room areas and centroids, plus applied rule configuration, actual, feasible and effective ratios or spreads, contributing rooms, measured areas, scores, penalties and violation deltas. |
| `floor_traffic_quality` | Route paths, endpoints, walking distances, detours and unreachable reasons for applicable rules. |
| `room_relationship_quality` | Applicable `rules` with the rule configuration, kind and score. Proximity entries include each source ID, nearest target ID, boundary distance and individual score. Clustering entries include participant IDs, the farthest pair and its centroid distance. The `applicable_rule_count` metric counts scored rules. |

### Independent diagnostics

After official `include_details=True` scoring, call `diagnose_skipped_evaluators` with the same
input and execution. If official scoring used a custom registry, pass it again.
When the gate fails, diagnostics attempt the enabled evaluators recorded as
skipped by that gate. Each `EvaluatorDiagnostic` records the evaluator key,
status (`completed`, `not_applicable`, `unavailable`, or `failed`), optional
evaluator execution and optional error. Independent executions have no official
allocation or contribution. The call preserves the original total and findings.
It can recover a valid pair's shared-wall measurement when unrelated geometry
interrupted the official measurement pass. Invalid or missing prerequisites
yield `unavailable`. Evaluator exceptions yield `failed` and later attempts
continue. A passed gate returns an empty tuple. A missing `include_details=True` breakdown raises
`ValueError`.

## Errors / failure conditions

`FloorPlanScoringError` subclasses cover invalid input, inconsistent scoring config,
registry errors, evaluator contract violations, and unexpected evaluator execution.
A critical score below threshold is a normal scoring result: `passed_critical=False`,
later groups are skipped, and no exception is required solely for failing the gate.
If no critical evaluator is applicable, the manager raises `EvaluatorExecutionError`.

## Usage example

```python
from fpg_core.domain import FloorPlan, FloorPlanRoom, FloorPlanGenerationSpec, FloorSpec, RoomId, RoomSizeSpec, RoomSpec, RoomType
from fpg_core.floor_plan_openings import DEFAULT_OPENING_CONFIG, OpeningGenerationRequest, generate_openings
from fpg_core.floor_plan_scoring import FloorPlanScoringRequest, create_default_config, score_floor_plan

source = FloorPlan(
    boundary=rectangle(0, 0, 60, 20),
    rooms=[
        FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(20, 0, 40, 20)),
        FloorPlanRoom(RoomId("bedroom"), RoomType.BEDROOM, "Bedroom", rectangle(0, 0, 20, 20)),
        FloorPlanRoom(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(40, 0, 60, 20)),
    ],
)
specification = FloorPlanGenerationSpec(
    floor=FloorSpec(width=60, length=20),
    rooms=tuple(RoomSpec(room.id, room.room_type, room.name, RoomSizeSpec(5, 30, 40, 600)) for room in source.rooms),
    room_relations=(),
)
opened = generate_openings(
    OpeningGenerationRequest(source), config=DEFAULT_OPENING_CONFIG
).result
if not opened.solved:
    raise RuntimeError(opened.message)
execution = score_floor_plan(
    FloorPlanScoringRequest(opened.floor_plan, specification),
    config=create_default_config(),
    include_details=True,
)
score = execution.result.total_score
```


## Important behavioral notes

Scoring does not mutate the plan or generation specification. Floor Traffic Quality uses openings to find walking paths. The old `FloorPlanScoringInput(..., profile=...)`
constructor form is no longer valid; use `config=`. Compatibility profile helper names
remain available only as aliases for the configuration object/helper.


## Warnings / diagnostics

Floor-plan scoring uses structured `ScoreFinding` values instead of free-form warning logs. Findings carry a code, message, severity, subject IDs, and evaluator-specific metrics where applicable. `FindingSeverity` values are `info`, `warning`, and `error`. In ``include_details=True``, `FloorPlanScoringDetails` exposes group results, evaluator execution results, findings, metrics, thresholds, contributions, and evaluator details; ``include_details=False`` keeps the normal `FloorPlanScoringResult` while omitting the `include_details=True` detail envelope.

## Public Export Inventory

### `fpg_core.floor_plan_scoring` exports (113)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `AESTHETIC_GROUP` | constant/type alias | `'aesthetic'` | Documented in the corresponding feature/shared section. |
| `BEDROOM_QUALITY_KEY` | constant/type alias | `'bedroom_quality'` | Documented in the corresponding feature/shared section. |
| `CRITICAL_GROUP` | constant/type alias | `'critical'` | Documented in the corresponding feature/shared section. |
| `DEFAULT_FLOOR_PLAN_SCORING_CONFIG` | dataclass/contract | `constructor has no separately inspectable signature` | Reusable configuration controlling how a floor plan is scored. |
| `DEFAULT_SCORING_PROFILE` | dataclass/contract | `constructor has no separately inspectable signature` | Reusable configuration controlling how a floor plan is scored. |
| `ENCLOSED_VOIDS_KEY` | constant/type alias | `'enclosed_voids'` | Documented in the corresponding feature/shared section. |
| `EXTRA_GROUP` | constant/type alias | `'extra'` | Documented in the corresponding feature/shared section. |
| `FUNCTIONAL_GROUP` | constant/type alias | `'functional'` | Documented in the corresponding feature/shared section. |
| `GEOMETRY_INTEGRITY_KEY` | constant/type alias | `'geometry_integrity'` | Documented in the corresponding feature/shared section. |
| `INWARD_RECESS_KEY` | constant/type alias | `'inward_recess'` | Documented in the corresponding feature/shared section. |
| `FLOOR_TRAFFIC_QUALITY_KEY` | constant/type alias | `floor_traffic_quality` | Functional evaluator key. |
| `FloorTrafficQualityEvaluator` | class/interface/registry | `()` | See [Floor Traffic Quality](#floor-traffic-quality). |
| `FloorTrafficQualitySettings` | `route_rules`, `walking_clearance`, `ideal_detour_ratio`, `zero_score_detour_ratio`, `distance_weight`, `detour_weight` |
| `FloorTrafficRule` | `source_type`, `target_type` |
| `ROOM_RELATIONSHIP_QUALITY_KEY` | constant/type alias | `'room_relationship_quality'` | Built-in functional evaluator key. |
| `LIVING_ROOM_BALANCE_KEY` | constant/type alias | `'living_room_balance'` | Documented in the corresponding feature/shared section. |
| `NATURAL_VENTILATION_KEY` | constant/type alias | `'natural_ventilation'` | Registered functional evaluator key; not enabled in the default profile. |
| `ROOM_SIZE_CONSISTENCY_KEY` | constant/type alias | `'room_size_consistency'` | Stable key for the configurable room-size consistency evaluator. |
| `BedroomQualityEvaluator` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `BedroomQualitySettings` | `area_compliance_weight`, `consistency_weight`, `full_spread_penalty_ratio`, `maximum_spread_penalty` |
| `EnclosedVoidsEvaluator` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `EnclosedVoidsSettings` | `area_tolerance` |
| `EvaluationStatus` | `COMPLETED`, `NOT_APPLICABLE`, `SKIPPED` |
| `EvaluatorContractError` | exception | `constructor has no separately inspectable signature` | Raised when an evaluator returns a result outside the common contract. |
| `EvaluatorExecutionError` | exception | `constructor has no separately inspectable signature` | Raised when an evaluator fails unexpectedly while scoring. |
| `EvaluatorExecutionResult` | `evaluator_key`, `group_key`, `status`, `raw_score`, `configured_weight`, `normalized_weight`, `contribution`, `threshold`, `passed_threshold`, `findings`, `metrics`, `visualization_payload` |
| `EvaluatorKey` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `EvaluatorRegistrationError` | exception | `constructor has no separately inspectable signature` | Raised for duplicate or missing evaluator registrations. |
| `EvaluatorRegistry` | class/interface/registry | `(evaluators: 'Iterable[FloorPlanEvaluator]' = ()) -> 'None'` | Documented in the corresponding feature/shared section. |
| `EvaluatorResult` | `evaluator_key`, `status`, `score`, `findings`, `metrics`, `visualization_payload` |
| `EvaluatorRule` | `key`, `group_key`, `settings`, `enabled`, `order`, `weight`, `minimum_score` |
| `FindingSeverity` | `INFO`, `WARNING`, `ERROR` |
| `FloorPlanEvaluator` | class/interface/registry | `()` | Common contract for all floor-plan evaluators. |
| `FloorPlanScoringConfig` | `groups`, `evaluators`, `critical_gates_only` |
| `FloorPlanScoringDetails` | `evaluator_results`, `findings` |
| `FloorPlanScoringError` | exception | `constructor has no separately inspectable signature` | Base exception for the floor-plan scoring package. |
| `FloorPlanScoringExecution` | constant/type alias | `_GenericAlias instance` | Documented in the corresponding feature/shared section. |
| `FloorPlanScoringInput` | dataclass/contract | `(floor_plan: 'FloorPlan', specification: 'FloorPlanGenerationSpec', config: 'FloorPlanScoringConfig') -> None` | Request-specific scoring data plus reusable scoring configuration. |
| `FloorPlanScoringResult` | `total_score`, `passed_critical`, `critical_failure`, `group_results`, `evaluator_results` |
| `GeometryIntegrityEvaluator` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `GeometryIntegritySettings` | `tolerance` |
| `GroupKey` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `GroupStatus` | `COMPLETED`, `FAILED`, `NOT_APPLICABLE`, `SKIPPED` |
| `InwardRecessEvaluator` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `InwardRecessSettings` | `max_depth_to_width_ratio`, `minimum_width`, `max_recess_levels`, `tolerance` |
| `InwardRecessVisualizationData` | `settings`, `recesses` |
| `RecessRoomBoundary` | `room_id`, `segments`, `shared_length` |
| `RecessSectionVisualization` | `polygons`, `width`, `depth`, `area`, `depth_to_width_ratio`, `level`, `parent_indices`, `direction`, `room_boundaries`, `violation_codes`, `entrances` |
| `RecessVisualization` | `region`, `entrance`, `direction`, `branch_count`, `sections` |
| `LivingRoomBalanceEvaluator` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `LivingRoomBalanceSettings` | `maximum_excess_ratio` |
| `DEFAULT_NATURAL_VENTILATION_SETTINGS` | dataclass/contract | `constructor has no separately inspectable signature` | Provisional physical and architectural evaluator defaults. |
| `DEFAULT_VENTILATION_ROOM_RULES` | tuple/contract | `tuple of VentilationRoomRule` | Explicit eligible targets and excluded room types. |
| `DirectionalRoomVentilationScore` | `wind_direction`, `weight`, `direction_status`, `age_based_ach`, `target_age_based_ach`, `score`, `meets_reliability_threshold`, `physical_metric_status`, `physical_metrics` |
| `NaturalVentilationEvaluation` | `status`, `overall_score`, `importance_weighted_room_mean`, `weakest_room_score`, `weakest_room_id`, `eligible_room_count`, `rooms`, `analysis`, `scoring_config`, `findings` |
| `NaturalVentilationEvaluator` | class/interface/registry | `()` | Registered functional evaluator; inactive in default scoring. |
| `NaturalVentilationEvaluatorSettings` | `scoring_config`, `ventilation_config`, `solver_config`, `metrics_config`, `wall_analysis_config` |
| `NaturalVentilationScoringConfig` | `room_rules`, `reliability_threshold`, `mean_directional_score_weight`, `worst_direction_score_weight`, `reliability_score_weight`, `weighted_room_mean_weight`, `weakest_room_weight`, `insufficient_renewal_score_threshold`, `source_attribution_fraction_threshold` |
| `RoomVentilationEvaluation` | `room_id`, `room_type`, `eligible`, `target_age_based_ach`, `importance_weight`, `directional_scores`, `weighted_mean_directional_score`, `worst_direction_score`, `worst_direction`, `reliability_score`, `reliable_directions`, `unreliable_directions`, `unavailable_directions`, `score`, `complete`, `findings` |
| `VentilationEvaluationStatus` | `COMPLETED`, `INCOMPLETE`, `NOT_APPLICABLE` |
| `VentilationRoomRule` | `room_type`, `eligible`, `target_age_based_ach`, `importance_weight` |
| `RoomClusteringRule` | `room_types` |
| `RoomProximityRule` | `source_type`, `target_type` |
| `RoomRelationshipQualityEvaluator` | class/interface/registry | `()` | See [Room Relationship Quality](#room-relationship-quality). |
| `RoomRelationshipQualitySettings` | `proximity_rules`, `clustering_rules` |
| `RoomAreaAggregation` | `MIN`, `AVERAGE`, `MAX`, `TOTAL` |
| `RoomSizeConsistencyEvaluator` | class/interface/registry | `()` | Evaluates configurable inter-type area ratios and same-type area spread. |
| `RoomSizeConsistencySettings` | `relation_rules`, `consistency_rules`, `default_full_penalty_ratio_delta` |
| `score_natural_ventilation_analysis` | `analysis`, `config` |
| `RoomSizeRelationRule` | `reference_type`, `compared_type`, `min_ratio`, `max_ratio`, `reference_aggregation`, `compared_aggregation`, `weight`, `full_penalty_ratio_delta` |
| `RoomTypeConsistencyRule` | `room_type`, `maximum_spread_ratio`, `weight`, `full_penalty_ratio_delta` |
| `ScoreFinding` | `code`, `message`, `severity`, `subject_ids`, `metrics` |
| `ScoreMetric` | `name`, `value`, `unit` |
| `ScoringConfigurationError` | exception | `constructor has no separately inspectable signature` | Raised when a scoring profile or registry is inconsistent. |
| `ScoringContext` | `floor_plan`, `include_details`, `floor_width`, `floor_length`, `floor_points`, `floor_polygon`, `rooms`, `room_specs`, `relations`, `rooms_by_id`, `specs_by_id`, `identity_redirects`, `room_union`, `geometry_build_error`, `shared_boundary_lengths`, `_scoring_config`, `_measurements` |
| `ScoringGroupResult` | `group_key`, `status`, `normalized_maximum`, `raw_score`, `contribution` |
| `ScoringGroupRule` | `key`, `enabled`, `order`, `weight` |
| `ScoringInputError` | exception | `constructor has no separately inspectable signature` | Raised when floor-plan or specification data is structurally broken. |
| `ScoringProfile` | dataclass/contract | `(groups: 'tuple[ScoringGroupRule, ...]', evaluators: 'tuple[EvaluatorRule, ...]', critical_gates_only: 'bool' = False) -> None` | Reusable configuration controlling how a floor plan is scored. |
| `create_default_config` | no arguments |
| `create_default_profile` | no arguments |
| `create_default_registry` | no arguments |
| `score_floor_plan` | `scoring_input`, `config`, `registry`, `include_details` |
| `EvaluatorDiagnostic` | `evaluator_key`, `status`, `evaluation`, `error` |
| `diagnose_skipped_evaluators` | `scoring_input`, `official`, `config`, `registry` |
| `validate_scoring_config` | `config` |
| `validate_scoring_input` | `floor_plan`, `specification` |

| `ARCHITECTURAL_RELATIONSHIP_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | architectural_room_relationship_quality |
| `ARCHITECTURAL_TRAFFIC_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | architectural_floor_traffic_quality |
| `EXTERIOR_SHAPE_QUALITY_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | exterior_shape_quality |
| `LIVING_SPACE_QUALITY_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | living_space_quality |
| `ROOM_SIZE_QUALITY_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | room_size_quality |
| `ArchitecturalRelationshipEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Size-aware proximity and clustering. |
| `ArchitecturalRelationshipSettings` | `relationships`, `reference_span`, `minimum_scale`, `maximum_scale` |
| `ArchitecturalTrafficEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Walking routes, coverage and private transit. |
| `ArchitecturalTrafficSettings` | `routes`, `route_weight`, `interference_weight`, `private_coverage_zero_ratio`, `heatmap_cell_size`, `complete_bedroom_routes`, `hallway_utilization_weight` |
| `ExteriorShapeQualityEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Gradual footprint complexity and recess assessment. |
| `ExteriorShapeQualitySettings` | `preferred_recess_ratio`, `short_wall_length`, `significant_step`, `local_turn_allowance`, `preferred_excess_turns`, `zero_excess_turns`, `reference_span`, `preferred_perimeter_ratio`, `zero_perimeter_ratio`, `recess_weight`, `local_weight`, `overall_weight`, `perimeter_weight` |
| `LivingSpaceQualityEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Two-sided residential living-space allocation. |
| `LivingSpaceQualitySettings` | `minimum_share`, `maximum_share`, `zero_below_share`, `zero_above_share`, `living_balance_weight`, `hallway_balance_weight`, `preferred_hallway_ratio`, `zero_score_hallway_ratio` |
| `RoomSizeQualityEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Combined area compliance and relative-size quality. |
| `RoomSizeQualitySettings` | `relative`, `area_weight`, `relative_weight` |

| `PRIVATE_ZONE_QUALITY_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | private_zone_quality |
| `PrivateZoneQualityEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Independent cumulative room-exposure scoring. |
| `PrivateZoneQualitySettings` | `walking_clearance`, `dining_penalty`, `living_penalty`, `other_room_penalty` |

| `EXTERIOR_EXPOSURE_COMPLIANCE_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | exterior_exposure_compliance |
| `ROOM_PLACEMENT_QUALITY_KEY` | constant/type alias | See [Opt-in architectural quality](#opt-in-architectural-quality). | room_placement_quality |
| `ExteriorExposureComplianceEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Binary exterior compliance with per-room findings. |
| `ExteriorExposureComplianceSettings` | `rear_minimum_length`, `bathroom_minimum_length`, `bedroom_minimum_length`, `kitchen_minimum_length`, `tolerance` |
| `RoomPlacementQualityEvaluator` | class/interface | See [Opt-in architectural quality](#opt-in-architectural-quality). | Independent geometric placement preferences. |
| `RoomPlacementQualitySettings` | `kitchen_rear_fraction`, `dining_minimum_length`, `bathroom_front_setback`, `kitchen_weight`, `dining_weight`, `bathroom_weight` |

Within one scoring execution the context lazily reuses directional exposure
measurements, navigation graphs by clearance, and selected privacy trips by
settings. Hallway utilization does not depend on evaluator execution order.
Caches are execution-local; no evaluator mutates the floor plan.

## API Compatibility

This document targets the current repository source tree, including entries listed as `Unreleased` in `CHANGELOG.md`. Package-wide release/version rules and the current metadata state are documented in [API_GUIDE.md](../API_GUIDE.md#api-versioning-and-compatibility).

| Export | Contract |
|---|---|
| `EvaluatorScoreSummary` | `evaluator_key`, `group_key`, `status`, `raw_score`, `configured_weight`, `normalized_weight`, `contribution`, `threshold`, `passed_threshold` |
| `FloorPlanScoringRequest` | `floor_plan`, `specification` |
| `decode_scoring_config` | `document` |
