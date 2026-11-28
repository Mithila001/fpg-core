# fpg-core Consumer API Guide

Supported package-wide contracts and shared types. Feature-specific calls, configuration, errors, and examples are in the [feature index](feature_documentations/README.md). This guide targets the current source tree, including unreleased changes; package metadata is not a claim of publication.

## Package Overview

`fpg-core` 0.2.0 is a synchronous Python library of typed domain contracts and
computational features for residential floor-plan generation. The supported
dependency direction is `consumer application -> fpg-core`. Consumers provide
configuration and request data and own orchestration, HTTP/API transport, persistence,
databases, jobs, cancellation, retries, logging, artifacts, UI, and deployment. The
package performs no hidden file, network, environment, or application-state I/O.

The package exposes independent features for buildable and usable land, input
preparation, candidate search/circulation/scoring, CP-SAT floor-plan solving,
post-processing, opening generation, and final-plan scoring. It does not expose a
mandatory end-to-end pipeline, server, CLI, storage layer, or configuration loader.

## Installation and Compatibility

### Python and distribution metadata

- Distribution name/version: `fpg-core` `0.2.0` from `pyproject.toml`.
- Python requirement: `>=3.11`; classifiers explicitly list Python 3.11 and 3.12.
- Package layout: `src/fpg_core`; build backend: `setuptools.build_meta`.
- The repository does not establish a public package-index URL. From a checkout,
  install with `python -m pip install -e .`; use `python -m pip install -e ".[dev]"`
  only when development tools are wanted.
- `src/fpg_core/py.typed` is packaged, so type checkers may treat the distribution as
  typed.

| Runtime dependency | Constraint | Consumer-visible role |
|---|---:|---|
| `optuna` | `>=3.6` | candidate-search optimization and seeded trials |
| `ortools` | `>=9.10` | CP-SAT floor-plan and opening solvers |
| `shapely` | `>=2.0` | geometry validation, transformation, and scoring |

The package version fallback in an uninstalled source checkout is `0.2.0`; installed
distributions report their metadata version. Consumers should use distribution
metadata as authoritative and should not infer compatibility from the fallback.

## Public Import Conventions

Use `fpg_core.<feature>` for feature operations and feature-owned contracts. Use
`fpg_core.domain` for canonical shared geometry, land, grid, generation-specification,
floor-plan, execution, ID, and enum contracts. The package root intentionally exports
only version/configuration conveniences. Implementation submodules are not preferred
consumer imports unless a feature section explicitly identifies a compatibility
surface.

### Package-wide aggregate configuration

`FpgCoreConfig` is an optional immutable aggregation boundary; individual operations
still receive only their feature config. It has no defaults:

```python
FpgCoreConfig(
    schema_version: int,
    project_units_per_meter: int,
    buildable_space: BuildableSpaceConfig,
    preprocessing: PreprocessingConfig,
    candidate_search: CandidateSearchConfig,
    candidate_scoring: candidate_scoring.ScoringConfig,
    floor_plan_solver: floor_plan_solver.ProfileCatalog,
    post_processing: floor_plan_post_processing.PostProcessingProfile,
    openings: floor_plan_openings.OpeningGenerationProfile,
    floor_plan_scoring: floor_plan_scoring.FloorPlanScoringConfig,
)
```

`validate_fpg_core_config(config) -> None` accepts only `FpgCoreConfig`, requires
`schema_version == 2` and positive `project_units_per_meter`, then validates all
cross-feature registries and policies. It requires usable-land values greater than
zero; buildable vertex limits of at least four with a positive coordinate cap;
candidate grids capped at no fewer than nine nodes; unique/consistent preprocessing
rules, ratios, and size ranges; known solver constraints; valid ordered processors;
known opening features/constraints; and known floor-plan scoring groups/evaluators.
It returns `None` on success and raises `FpgCoreConfigError` (a `ValueError`) on
failure. It does not load configuration from disk or the environment.

`BuildableSpaceConfig(active_profile, usable_land_constraints, validation_limits)`
collects the three shared buildable/usable-land policies. The package-root
`CandidateSearchConfig` and `PreprocessingConfig` are the same canonical classes
exported by their feature roots. `canonical_aspect_ratio` is also re-exported as a
convenience.

## Global Units and Geometry Conventions

- The package does not impose metres, feet, or another physical unit. All coordinates,
  lengths, widths, tolerances, and distances for a request use the same project unit;
  areas use square project units. `project_units_per_meter` is consumer-supplied
  reference metadata and must be a positive integer.
- Points use Cartesian `(x, y)` coordinates. `Polygon.points` is the ordered boundary;
  feature validators state when closure, orientation, convexity, rectilinearity, or
  grid alignment is required.
- Solver `coordinate_scale` values convert project coordinates into integer CP-SAT
  units. Larger scales preserve more fractional precision and increase model size.
- `RoomId`, `OpeningId`, `EvaluatorKey`, and `GroupKey` are `NewType` string identities:
  construct them from strings; runtime values remain strings.
- Frozen dataclasses are immutable shallow contracts. `FloorPlan` and its `rooms`,
  `openings`, `identity_redirects`, and `applied_transformations` collections are
  intentionally mutable and use per-instance factories.

## Execution Modes and Common Return Envelopes

`ExecutionMode` has exactly `PRODUCTION = "production"` and `DEBUG = "debug"`.
Features returning `FeatureExecution[TResult, TDetails]` always return
`result`, `details`, and `metadata`. `metadata` is
`ExecutionMetadata(mode: ExecutionMode, duration_seconds: float)`. PRODUCTION returns
the same result type with `details=None`; DEBUG returns the documented detail type.
Candidate scoring is the sole feature here that returns its `ScoringResult` directly
and accepts the mode only for evaluator context/debug payload policy.

| Mode | Main result | `details` | Metadata |
|---|---|---|---|
| `PRODUCTION` | always the feature result contract | `None` | mode and total duration |
| `DEBUG` | identical result contract | feature-specific details | mode and total duration |

Returned failure statuses are normal results and are distinct from raised validation,
configuration, registry, and processing exceptions. Each feature section identifies
which mechanism it uses.

## Feature Documentation Index

| Feature | Consumer document | Preferred operation |
|---|---|---|
| Buildable Land | [buildable_land.md](feature_documentations/buildable_land.md) | `calculate_buildable_land` |
| Usable Land | [usable_land.md](feature_documentations/usable_land.md) | `find_usable_land` |
| Floor Plan Preprocessing | [floor_plan_preprocessing.md](feature_documentations/floor_plan_preprocessing.md) | `prepare_generation_input` |
| Candidate Search | [candidate_search.md](feature_documentations/candidate_search.md) | `search_candidates` |
| Candidate Circulation | [candidate_circulation.md](feature_documentations/candidate_circulation.md) | `refine_candidate_circulation` |
| Candidate Scoring | [candidate_scoring.md](feature_documentations/candidate_scoring.md) | `evaluate_candidate` |
| Floor Plan Solver | [floor_plan_solver.md](feature_documentations/floor_plan_solver.md) | `generate_floor_plan` |
| Floor Plan Post-Processing | [floor_plan_post_processing.md](feature_documentations/floor_plan_post_processing.md) | `post_process_floor_plan` |
| Floor Plan Openings | [floor_plan_openings.md](feature_documentations/floor_plan_openings.md) | `generate_openings` |
| Geometry Analysis | [geometry_analysis.md](feature_documentations/geometry_analysis.md) | `detect_recesses`, `detect_voids`, `WalkingNavigation` |
| Floor Plan Scoring | [floor_plan_scoring.md](feature_documentations/floor_plan_scoring.md) | `score_floor_plan` |
## Reusable Example Fixtures

Several feature examples below reuse these fully constructed public contracts. Copy
this block first when running an example that names an `example_*` value.

```python
from fpg_core.domain import (
    CandidateMap,
    CandidatePoint,
    CirculationRouteRule,
    CirculationTrafficClass,
    DestinationSelection,
    FloorPlan,
    FloorPlanGenerationSpec,
    FloorPlanRoom,
    FloorSpec,
    HallwayRoomCountRange,
    Point,
    Polygon,
    ResolvedCandidateGrid,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)


def rectangle(x1: float, y1: float, x2: float, y2: float) -> Polygon:
    return Polygon((Point(x1, y1), Point(x2, y1), Point(x2, y2), Point(x1, y2)))


example_specification = FloorPlanGenerationSpec(
    floor=FloorSpec(width=40, length=20),
    rooms=(
        RoomSpec(
            RoomId("living"),
            RoomType.LIVING_ROOM,
            "Living",
            RoomSizeSpec(5, 20, 40, 400),
        ),
        RoomSpec(
            RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", RoomSizeSpec(5, 15, 40, 200)
        ),
        RoomSpec(
            RoomId("hallway"), RoomType.HALLWAY, "Hallway", RoomSizeSpec(5, 10, 20, 200)
        ),
    ),
    room_relations=(),
)
example_grid = ResolvedCandidateGrid(
    x_positions=(0, 5, 10, 15, 20, 25, 30, 35, 40),
    y_positions=(0, 5, 10, 15, 20),
)
example_hallway_range = HallwayRoomCountRange(maximum=1, minimum=1)
example_candidate = CandidateMap(
    grid=example_grid,
    points=(
        CandidatePoint(RoomId("living"), 5, 5, RoomType.LIVING_ROOM),
        CandidatePoint(RoomId("kitchen"), 25, 5, RoomType.KITCHEN),
        CandidatePoint(RoomId("hallway"), 35, 5, RoomType.HALLWAY),
    ),
)
example_floor_plan = FloorPlan(
    boundary=rectangle(0, 0, 40, 20),
    rooms=[
        FloorPlanRoom(
            RoomId("living"), RoomType.LIVING_ROOM, "Living", rectangle(0, 0, 20, 20)
        ),
        FloorPlanRoom(
            RoomId("kitchen"), RoomType.KITCHEN, "Kitchen", rectangle(20, 0, 30, 20)
        ),
        FloorPlanRoom(
            RoomId("hallway"), RoomType.HALLWAY, "Hallway", rectangle(30, 0, 40, 20)
        ),
    ],
)
example_route_rule = CirculationRouteRule(
    id=1,
    name="living-to-kitchen",
    source_room_type=RoomType.LIVING_ROOM,
    destination_room_type=RoomType.KITCHEN,
    destination_selection=DestinationSelection.ALL_MATCHING,
    traffic_class=CirculationTrafficClass.PUBLIC,
    allowed_transit_room_types=(RoomType.HALLWAY,),
    importance_weight=1.0,
)
```

## Shared Domain Contract Reference

All contracts in this section are public from `fpg_core.domain`. `RoomId`,
`OpeningId`, `EvaluatorKey`, and `GroupKey`-style identifiers are string-based typed
aliases; construct them from non-empty strings where the owning feature requires it.

### Execution contracts

```python
ExecutionMode.PRODUCTION  # "production"
ExecutionMode.DEBUG       # "debug"

ExecutionMetadata(mode: ExecutionMode, duration_seconds: float)
FeatureExecution[TResult, TDetails](
    result: TResult,
    details: TDetails | None,
    metadata: ExecutionMetadata,
)
```

Duration is finite, non-negative, and measured in seconds. Except for Candidate
Scoring's documented direct `ScoringResult`, feature operations in this reference
return this envelope. DEBUG changes only `details` collection; it does not change the
normal result type.

### Geometry contracts

```python
Point(x: float, y: float)
Segment(start: Point, end: Point)
Polygon(points: tuple[Point, ...])
```

Coordinates and lengths use consumer project units; areas use square project units.
`Polygon` stores an ordered boundary without an implied coordinate conversion.
Feature-specific validation determines whether closing duplicates, orientation,
convexity, or rectilinearity are accepted.

### Land contracts

```python
BuildableSpaceRequestData(
    land_boundary: Polygon,
    roads: tuple[RoadAttachment, ...],
)
RoadAttachment(
    boundary_edge_index: int,
    role: RoadRole,
    road_type: RoadType,
)
ValidationLimits(
    minimum_vertex_count: int,
    maximum_vertex_count: int,
    maximum_absolute_coordinate: int,
)
SetbackProfile(
    name: str,
    status: str,
    description: str,
    calculation_mode: SetbackCalculationMode,
    base_setbacks: Mapping[LandSide, int],
    road_adjustments: Mapping[RoadType, Mapping[LandSide, int]],
)
```

`LandSide` values are `front`, `back`, `left`, and `right`. Current setback
calculation uses `SetbackCalculationMode.BASE_PLUS_ROAD_ADJUSTMENT`. `NormalizedLand`
contains `boundary`, ordered `LandEdge(index, source_edge_index, segment)` values,
and `main_entry_road`. `BuildableLand(boundary, area, edge_setbacks)` stores
`EdgeSetback(edge_index, side, base_setback, road_adjustment, final_setback,
road_type=None)`. `UsableLand(boundary, width, length, area,
floor_width_alignment, entry_road_edge_index)` uses `FloorWidthAlignment` values
`parallel_to_entry_road` and `perpendicular_to_entry_road`.

`UsableLandConstraints(minimum_width, minimum_length, search_resolution,
maximum_sweep_lines)` remains a shared compatibility/reference-data contract;
standalone Usable Land execution uses `UsableLandConfig`.

### Candidate and grid contracts

```python
ResolvedCandidateGrid(
    x_positions: tuple[int | float, ...],
    y_positions: tuple[int | float, ...],
)
CandidatePoint(
    room_id: RoomId,
    x: float,
    y: float,
    room_type: RoomType | None = None,
    hint_index: int = 1,
)
CandidateMap(
    grid: ResolvedCandidateGrid,
    points: tuple[CandidatePoint, ...],
)
HallwayRoomCountRange(maximum: int, minimum: int = 1)
```

Grid positions must describe strictly increasing, uniformly spaced axes. Derived
properties provide spacing, dimensions, node counts, coordinate/index conversion,
and interior-node iteration. Candidate points must use unique `(room_id,
hint_index)` identities; individual features impose grid-alignment and capacity
rules. `CandidateSearchSpace(origin_x, origin_y, width, length, grid_spacing)` is a
legacy/derived grid description; use `ResolvedCandidateGrid` for exact execution.

Shared circulation contracts are
`CirculationRouteRule(id, name, source_room_type, destination_room_type,
destination_selection, traffic_class, allowed_transit_room_types,
importance_weight, required_transit_room_types=(), allow_global_transit=True,
distance_policy=None)`, `RouteDistancePolicy(preferred_max_grid_steps,
over_limit_score_multiplier)`,
`GridRoutingCostProfile(empty_node_cost, traversable_hint_node_cost, turn_cost,
perimeter_bias_max_cost)`, and `HallwayClassification(room_id, hint_index,
traffic_class)`. Required transit is an any-of intermediate-room-type requirement and
the configured required types are traversable for that route. Destination selection
values are `all_matching`, `lowest_cost_match`, and `assigned_relation`; traffic classes are `public` and
`private`; hallway classifications add `mixed`, `unclassified`, and `unused`.

### Generation specification contracts

```python
FloorSpec(width: float, length: float)
RoomSizeSpec(
    min_width: float,
    max_width: float,
    min_area: float,
    max_area: float,
    width_axis: RoomWidthAxis = RoomWidthAxis.ANY,
)
RoomSpec(id: RoomId, room_type: RoomType, name: str, size: RoomSizeSpec)
RoomRelationSpec(
    source_room_id: RoomId,
    target_room_ids: tuple[RoomId, ...],
    match_policy: MatchPolicy,
    strength: ConstraintStrength,
)
FloorPlanGenerationSpec(
    floor: FloorSpec,
    rooms: tuple[RoomSpec, ...],
    room_relations: tuple[RoomRelationSpec, ...],
)
```

`MatchPolicy` values are `and` and `or`; `ConstraintStrength` values are `hard` and
`soft`; `RoomWidthAxis` values are `any`, `x`, and `y`. `RoomType` serialized values
include `bedroom`, `living_room`, `kitchen`, `bathroom`, `attached_bathroom`,
`hallway`, `veranda`, `garage`, and `dining_room`. Features validate positive finite
floor/room dimensions, unique IDs, relation references, and domain-specific count or
fit requirements.

### Floor-plan contracts

```python
FloorPlanRoom(
    id: RoomId,
    room_type: RoomType,
    name: str,
    boundary: Polygon,
    role: RoomRole = RoomRole.STANDARD,
    parent_room_id: RoomId | None = None,
    metadata: RoomMetadata = RoomMetadata(),
)
FloorPlanOpening(
    id: OpeningId,
    opening_type: OpeningType,
    purpose: OpeningPurpose,
    start: Point,
    end: Point,
    connected_room_ids: tuple[RoomId, ...] = (),
)
FloorPlan(
    boundary: Polygon,
    rooms: list[FloorPlanRoom],
    openings: list[FloorPlanOpening] = [],
    identity_redirects: dict[RoomId, RoomId] = {},
    applied_transformations: set[str] = set(),
)
```

The displayed mutable defaults are created per instance by factories. `RoomRole`
values are `standard` and `solver_placeholder`.
`RoomMetadata(source_room_ids=(), applied_transformations=())` records provenance.
Opening types are `door` and `window`; purposes are `room_connection`,
`main_entrance`, `secondary_entrance`, and `daylight`. Geometry-changing post-processing
mutates the supplied `FloorPlan`; opening generation and both scoring features do not.

## Cross-Feature Compatibility Reference

These are compatibility edges, not a package-mandated pipeline.

| Producer | Output | Consumer | Required compatibility |
|---|---|---|---|
| Buildable Land | `BuildableLandResult.buildable_land`, `.normalized_land` | Usable Land | pass both objects from the same buildable-land execution; normalized edge/source indexes identify the same parcel |
| Preprocessing | `PreparedGenerationInput.candidate_grid`, `.hallway_room_count_range`, `.generation_spec` | Candidate Search | targets must represent the same specification; hallway target count equals the prepared maximum; use the exact resolved grid |
| Candidate Search | `CandidateMap` | Candidate Circulation / Candidate Scoring | preserve the exact `ResolvedCandidateGrid`; room IDs/types and hallway hint identities must remain consistent |
| Candidate Circulation | refined `CandidateMap`, classifications | Floor Plan Solver hints / later scoring | unused and safely consolidated hallway points are absent from the returned map; required-transit routing is already enforced; consumers must keep room/spec identities consistent |
| Floor Plan Solver | `FloorPlan` | Post-Processing | use the same `FloorPlanGenerationSpec` where processors need specification identity |
| Post-Processing | mutable `FloorPlan` result | Openings / Floor Plan Scoring | consume the returned/mutated plan and its `identity_redirects`; do not retain stale pre-transformation room identities |
| Openings | copied `FloorPlan` with generated openings | Floor Plan Scoring | scoring accepts openings but does not mutate them; run openings after geometry-changing post-processing if openings are to remain aligned |

No automatic adapter converts `CandidatePoint` values into `RoomPlacementHint`; the
consumer maps shared room IDs and coordinates explicitly. Candidate scoring and final
floor-plan scoring are different contracts and their scores are not interchangeable.

## Extension and Registry APIs

Registry instances are mutable runtime dependencies. Registration keys/IDs must be
unique; a configured key must resolve before execution.

| Feature | Interface contract | Registry operations | Duplicate/unknown behavior |
|---|---|---|---|
| Candidate Scoring | `CandidateEvaluator.key -> EvaluatorKey`; `evaluate(context: ScoringContext, settings: Mapping[str, Any]) -> EvaluatorResult` | `EvaluatorRegistry(evaluators=())`, `.register(evaluator)`, `.get(key)`, `.contains(key)` | `EvaluatorRegistrationError` |
| Floor Plan Solver | hard: `key: str`, `apply(context, settings) -> None`; soft: `key: str`, `build_penalties(context, settings) -> tuple[PenaltyTerm, ...]` | `ConstraintRegistry()`, `.register_hard`, `.register_soft`, `.get_hard`, `.get_soft`, `.validate_config`; `.validate_profile` is a compatibility alias | `InvalidProfileError` for duplicate; `UnknownConstraintError` for lookup |
| Post-Processing | `FloorPlanProcessor` declares `processor_id`, `description`, `config_type`, optional `prerequisites`; `.is_applicable(floor_plan, context, config) -> tuple[bool, str]`; `.process(floor_plan, context, config) -> ProcessorOutcome` | `ProcessorRegistry(processors=())`, `.register`, `.resolve`, `.processor_ids` | `ConfigurationError` |
| Openings | feature declares `feature_id: str`; `build_demands(prepared, config) -> tuple[OpeningDemand, ...]` | `OpeningFeatureRegistry()`, `.register`, `.resolve` | `OpeningConfigurationError` |
| Floor Plan Scoring | `FloorPlanEvaluator.key`, `.settings_type`, `.evaluate(context, settings) -> EvaluatorResult` | `EvaluatorRegistry(evaluators=())`, `.register`, `.get`, `.contains` | `EvaluatorRegistrationError` |

Use each feature's `create_default_registry()` when retaining shipped behavior and add
custom entries before passing the registry to the operation. Candidate scoring makes
`registry` and `config` required keyword arguments; other registry-enabled operations
accept `None` and build the shipped registry. Extension implementations must return
the exact documented result contract and respect the mode's visualization/debug policy.

## Public Exception and Status Reference

| Feature | Raised public family | Returned status values |
|---|---|---|
| Buildable Land | `BuildableLandError(code, message, details=None)`, plus early `TypeError`/`ValueError` | none; success returns a result |
| Usable Land | `UsableLandError(code, message, details=None)`, plus early `TypeError`/`ValueError` | none; failure to find land raises |
| Preprocessing | `FloorPlanPreprocessingError(message, code=None, details=None)` and exported stage subclasses | none; validation/preparation failures raise |
| Candidate Search | `CandidateSearchError`; `CandidateSearchStateError` for invalid ask/tell/session state | none; no valid completed trial raises |
| Candidate Circulation | `CandidateCirculationError` and exported input/grid/path subclasses | none; route/input failures raise |
| Candidate Scoring | scoring/input/configuration/registration/execution/contract errors described in its section | `EvaluationStatus`: `completed`, `not_applicable`, `skipped` |
| Floor Plan Solver | `FloorPlanSolverError` family | `optimal`, `feasible`, `infeasible`, `model_invalid`, `unknown` |
| Post-Processing | `PostProcessingError` family for configuration/validation/processor/rollback faults | pipeline `success`/`failed`; processor `changed`, `no_change`, `not_applicable`, `failed`, `skipped` |
| Openings | `OpeningGenerationError`; `OpeningConfigurationError` | `optimal`, `feasible`, `infeasible`, `model_invalid`, `unknown`, `invalid_input` |
| Floor Plan Scoring | `FloorPlanScoringError` and exported input/configuration/registry/execution/contract subclasses | evaluator `completed`/`not_applicable`/`skipped`; group `completed`/`failed`/`not_applicable`/`skipped` |

Returned solver/pipeline/opening failures do not raise merely because the status is not
successful. Check the result status and optional payload before access. Exception
families used internally but not feature-root-exported are not preferred import
surfaces; consumers may catch the documented feature-root base class.

## Built-in Defaults and Profiles Reference

| Feature | Public default/profile | Exact role and important values |
|---|---|---|
| Candidate Scoring | `create_default_config()` | enables zone suitability, exterior clearance, circulation quality, spatial occupancy, and functional group purity, each with weight 1.0; spatial distribution is disabled |
| Floor Plan Solver | `DEFAULT_PROFILES`; three named constants | `initial_generation`: 5 s, optional candidate hints; `refinement_a`: 2 s, required existing plan, position/size tolerance 10; `refinement_b`: 2 s, required existing plan, tolerances 5. All use coordinate scale 1, enforce `hallway_shared_wall` with a maximum shared wall of 12 project units, and enable the configurable bathroom hallway sharing rule (one unrestricted side plus 10 project units across other sides); all enabled soft constraints default to weight 1 and contribute one 0?100 penalty each |
| Post-Processing | `INITIAL_GENERATION_PROFILE` | order: placeholder removal, grid snap, problem-driven wall extension, hallway merge, rectilinear simplification; tolerance `1e-6`, grid 1, rejects existing openings |
| Openings | `DEFAULT_OPENING_CONFIG` / `DEFAULT_OPENING_PROFILE` | name `default_openings`; features `interior_doors`, `exterior_doors`, `windows`; mandatory main and secondary entrances and room access; room-specific window and interior door policies; connection limits; 10 s, one worker, seed 0 |
| Floor Plan Scoring | `DEFAULT_FLOOR_PLAN_SCORING_CONFIG` / `DEFAULT_SCORING_PROFILE` | critical group: geometry integrity, enclosed voids, inward recess, each threshold 100; functional group: `room_size_consistency` weight 2 and `room_relationship_quality` weight 1. Legacy living/bedroom evaluators remain registered but are not enabled by default |

Buildable Land, Usable Land, Preprocessing, Candidate Search, and Candidate
Circulation intentionally ship no universal jurisdiction/project profile. Their
consumer supplies domain policy. Defaults shown in individual constructors are
package defaults, not building-code recommendations.

## Compatibility Aliases and Legacy Surfaces

| Compatibility name | Canonical surface | Behavioral difference / migration |
|---|---|---|
| `PreprocessingPolicy`, `PreprocessingReferenceData` | `PreprocessingConfig` | identical runtime class; use `PreprocessingConfig` in new code |
| `CandidateSearchSpaceSelection` | `CandidateGridSelection` | identical runtime class; search-space properties are derived views |
| `CandidateSearchSpace` | `ResolvedCandidateGrid` | legacy origin/size/spacing description; execution requires the resolved grid |
| circulation `TrafficClass` | `CirculationTrafficClass` | identical enum object |
| circulation `GridNode` | `CirculationGridNode` | identical dataclass object |
| `GenerationProfile` | `FloorPlanSolverConfig` | identical runtime class; request field is `config`, not the removed `profile` keyword |
| `ConstraintRegistry.validate_profile()` | `.validate_config()` | same validation; retained for source compatibility |
| `PostProcessingProfile` | `FloorPlanPostProcessingConfig` | identical runtime class |
| `OpeningGenerationProfile` | `FloorPlanOpeningsConfig` | identical type alias |
| `DEFAULT_OPENING_PROFILE` | `DEFAULT_OPENING_CONFIG` | same object |
| `ScoringProfile` | `FloorPlanScoringConfig` | identical runtime class |
| `DEFAULT_SCORING_PROFILE` | `DEFAULT_FLOOR_PLAN_SCORING_CONFIG` | same object |
| `create_default_profile()` | `create_default_config()` | returns the same floor-plan scoring config |

These names are active compatibility exports; source does not mark them deprecated.
The current migration-relevant breaking change is the floor-plan solver request field
rename from `profile=` to `config=`. The serialized/result field
`FloorPlanSolveResult.profile_name` remains unchanged.

## Consumer Migration Notes - 2026-09-30

The current source contains these migration-relevant behavior/contract changes from
the previously documented version:

| Area | Previous documented behavior | Current behavior / consumer action |
|---|---|---|
| Candidate Circulation | route rules had no required-transit field; cleanup removed only unused hallways | `CirculationRouteRule.required_transit_room_types=()` is available; default circulation config now also performs conservative hallway consolidation. Set `HallwayConsolidationConfig(enabled=False)` to retain unused-only cleanup. |
| Floor Plan Scoring | default functional scoring used `living_room_balance` and `bedroom_quality` | default functional scoring now uses `room_size_consistency` plus `room_relationship_quality`. Custom configs may still use the legacy evaluator classes/keys. `FloorPlanScoringInput` uses `config=`, not the removed `profile=` field. |
| Floor Plan Openings | hallway/attached-bathroom compatibility included hidden implementation behavior; room access was not a mandatory graph constraint; door placement was center-oriented | `FeaturePolicy.allowed_room_pairs` is authoritative; `required_room_access` is structurally mandatory; required room types must connect to exactly one main entrance; doors prefer wall ends according to `door_placement_priority`. Consumers constructing custom `enabled_constraints` or `FeaturePolicy` must update them. |
| Floor Plan Solver | supplied hallways had hard dimensions/connectivity but no shared-wall cap or dedicated compactness objective | all built-in profiles enforce `hallway_shared_wall` with `maximum_shared_wall=12.0` and enable `hallway_efficiency`, which penalizes total hallway area and excessive length. The solver still cannot remove supplied hallway rooms. Tune both through `DefaultProfileSettings` or replace/remove the corresponding constraints. |

## Consumer Integration Checklist

- [ ] Install on Python 3.11 or newer and import through feature roots/domain.
- [ ] Construct the exact request and config type; do not interchange package-root
  aggregate config sections with feature-local config wrappers unless documented.
- [ ] Keep one project unit/coordinate system throughout a related request.
- [ ] Preserve room IDs, candidate grids, source-edge indexes, and identity redirects
  across compatible features.
- [ ] Handle every returned status separately from raised exceptions.
- [ ] Do not assume DEBUG details exist in PRODUCTION.
- [ ] Respect mutation behavior: post-processing mutates its `FloorPlan`; opening
  generation returns a copy; scoring/search inputs are not mutated.
- [ ] Set solver/search seeds and a single solver worker where repeatable tests matter.
- [ ] Calibrate jurisdiction/domain parameters; package defaults are not regulations.

## Shared Public Export Inventory

### `fpg_core` exports (8)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `__version__` | constant/type alias | `'0.2.0'` | Documented in the corresponding feature/shared section. |
| `BuildableSpaceConfig` | dataclass/contract | `(active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') -> None` | BuildableSpaceConfig(active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') |
| `CandidateSearchConfig` | dataclass/contract | `(trial_count: 'int' = 500, max_grid_node_count: 'int' = 250000, random_seed: 'int \| None' = None) -> None` | Reusable controls for how Candidate Search performs a search. |
| `FpgCoreConfig` | dataclass/contract | `(schema_version: 'int', project_units_per_meter: 'int', buildable_space: 'BuildableSpaceConfig', preprocessing: 'PreprocessingConfig', candidate_search: 'CandidateSearchConfig', candidate_scoring: 'CandidateScoringConfig', floor_plan_solver: 'ProfileCatalog', post_processing: 'PostProcessingProfile', openings: 'OpeningGenerationProfile', floor_plan_scoring: 'FloorPlanScoringConfig') -> None` | FpgCoreConfig(schema_version: 'int', project_units_per_meter: 'int', buildable_space: 'BuildableSpaceConfig', preprocessing: 'PreprocessingConfig', candidate_search: 'CandidateSearchConfig', candidate_scoring: 'CandidateScoringConfig', floor_plan_solver: 'ProfileCatalog', post_processing: 'PostProcessingProfile', openings: 'OpeningGenerationProfile', floor_plan_scoring: 'FloorPlanScoringConfig') |
| `FpgCoreConfigError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `PreprocessingConfig` | dataclass/contract | `(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) -> None` | PreprocessingConfig(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) |
| `validate_fpg_core_config` | function | `validate_fpg_core_config(config: 'FpgCoreConfig') -> 'None'` | Documented in the corresponding feature/shared section. |
| `canonical_aspect_ratio` | function | `canonical_aspect_ratio(value: 'float', rules: 'tuple[AspectRatioRule, ...]', *, tolerance: 'float' = 1e-06) -> 'float \| None'` | Documented in the corresponding feature/shared section. |


### `fpg_core.domain` exports (59)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `BuildableLand` | dataclass/contract | `(boundary: 'Polygon', area: 'float', edge_setbacks: 'tuple[EdgeSetback, ...]') -> None` | BuildableLand(boundary: 'Polygon', area: 'float', edge_setbacks: 'tuple[EdgeSetback, ...]') |
| `BuildableSpaceErrorCode` | enum | `INVALID_REQUEST='invalid_request'; INVALID_LAND_BOUNDARY='invalid_land_boundary'; NON_CONVEX_LAND='non_convex_land'; SELF_INTERSECTING_LAND='self_intersecting_land'; INVALID_ROAD_ATTACHMENT='invalid_road_attachment'; MULTIPLE_MAIN_ENTRY_ROADS='multiple_main_entry_roads'; UNSUPPORTED_ROAD_TYPE='unsupported_road_type'; REFERENCE_DATA_ERROR='reference_data_error'; SETBACK_ELIMINATES_BUILDABLE_LAND='setback_eliminates_buildable_land'; BUILDABLE_LAND_CALCULATION_FAILED='buildable_land_calculation_failed'; NO_USABLE_LAND_FOUND='no_usable_land_found'; SEARCH_LIMIT_EXCEEDED='search_limit_exceeded'; USABLE_LAND_CALCULATION_FAILED='usable_land_calculation_failed'; UNEXPECTED_BUILDABLE_SPACE_ERROR='unexpected_buildable_space_error'` | Documented in the corresponding feature/shared section. |
| `BuildableSpaceReferenceData` | dataclass/contract | `(schema_version: 'int', project_units_per_meter: 'int', active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') -> None` | BuildableSpaceReferenceData(schema_version: 'int', project_units_per_meter: 'int', active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') |
| `BuildableSpaceRequestData` | dataclass/contract | `(land_boundary: 'Polygon', roads: 'tuple[RoadAttachment, ...]') -> None` | BuildableSpaceRequestData(land_boundary: 'Polygon', roads: 'tuple[RoadAttachment, ...]') |
| `BuildableSpaceResult` | dataclass/contract | `(original_land_area: 'float', buildable_land: 'BuildableLand', usable_land: 'UsableLand', reference_profile: 'str', project_units_per_meter: 'int') -> None` | BuildableSpaceResult(original_land_area: 'float', buildable_land: 'BuildableLand', usable_land: 'UsableLand', reference_profile: 'str', project_units_per_meter: 'int') |
| `BuildableSpaceStage` | enum | `REQUEST_VALIDATION='request_validation'; REFERENCE_DATA='reference_data'; BUILDABLE_LAND='buildable_land'; USABLE_LAND='usable_land'; RESPONSE='response'` | Documented in the corresponding feature/shared section. |
| `CandidateMap` | dataclass/contract | `(grid: 'ResolvedCandidateGrid', points: 'tuple[CandidatePoint, ...]') -> None` | A candidate hint map coupled to the exact grid that produced it. |
| `CandidatePoint` | dataclass/contract | `(room_id: 'RoomId', x: 'float', y: 'float', room_type: 'RoomType \| None' = None, hint_index: 'int' = 1) -> None` | A reusable room hint coordinate passed between generation features. |
| `CandidateSearchSpace` | dataclass/contract | `(origin_x: 'Coordinate', origin_y: 'Coordinate', width: 'int', length: 'int', grid_spacing: 'int') -> None` | Centered, divisible Candidate Search rectangle in floor coordinates. |
| `CirculationGrid` | dataclass/contract | `(width: 'float', length: 'float', scale: 'float', origin_x: 'float' = 0.0, origin_y: 'float' = 0.0) -> None` | Axis-aligned routing grid expressed in project units. |
| `CirculationGridNode` | dataclass/contract | `(x_index: 'int', y_index: 'int', x: 'float', y: 'float') -> None` | One grid node used by an orthogonal circulation path. |
| `CirculationRouteRule` | dataclass/contract | `(id, name, source_room_type, destination_room_type, destination_selection, traffic_class, allowed_transit_room_types, importance_weight, required_transit_room_types=(), allow_global_transit=True, distance_policy=None)` | Shared routing rule including transit control and optional distance policy. |
| `CirculationTrafficClass` | enum | `PUBLIC='public'; PRIVATE='private'` | Architectural traffic carried by a configured route. |
| `ConstraintStrength` | enum | `HARD='hard'; SOFT='soft'` | Documented in the corresponding feature/shared section. |
| `DestinationSelection` | enum | `ALL_MATCHING='all_matching'; LOWEST_COST_MATCH='lowest_cost_match'; ASSIGNED_RELATION='assigned_relation'` | Determines which matching destinations a route rule selects. |
| `RouteDistancePolicy` | dataclass/contract | `RouteDistancePolicy(preferred_max_grid_steps, over_limit_score_multiplier)` | Optional soft route-length penalty. |
| `EdgeClassification` | dataclass/contract | `(edge_index: 'int', side: 'LandSide') -> None` | EdgeClassification(edge_index: 'int', side: 'LandSide') |
| `EdgeSetback` | dataclass/contract | `(edge_index: 'int', side: 'LandSide', base_setback: 'int', road_adjustment: 'int', final_setback: 'int', road_type: 'RoadType \| None' = None) -> None` | EdgeSetback(edge_index: 'int', side: 'LandSide', base_setback: 'int', road_adjustment: 'int', final_setback: 'int', road_type: 'RoadType \| None' = None) |
| `ExecutionMetadata` | dataclass/contract | `(mode: 'ExecutionMode', duration_seconds: 'float') -> None` | Small execution-wide metadata shared by all feature operations. |
| `ExecutionMode` | enum | `PRODUCTION='production'; DEBUG='debug'` | Controls how much non-result execution data a feature may collect. |
| `FeatureExecution` | dataclass/contract | `(result: 'TResult', details: 'TDetails \| None', metadata: 'ExecutionMetadata') -> None` | Standard envelope returned by completed FPG Core feature operations. |
| `FloorPlan` | dataclass/contract | `(boundary: fpg_core.domain.geometry.Polygon, rooms: list[fpg_core.domain.floor_plan.FloorPlanRoom], openings: list[fpg_core.domain.floor_plan.FloorPlanOpening] = <factory>, identity_redirects: dict[fpg_core.domain.floor_plan_spec.RoomId, fpg_core.domain.floor_plan_spec.RoomId] = <factory>, applied_transformations: set[str] = <factory>) -> None` | FloorPlan(boundary: fpg_core.domain.geometry.Polygon, rooms: list[fpg_core.domain.floor_plan.FloorPlanRoom], openings: list[fpg_core.domain.floor_plan.FloorPlanOpening] = <factory>, identity_redirects: dict[fpg_core.domain.floor_plan_spec.RoomId, fpg_core.domain.floor_plan_spec.RoomId] = <factory>, applied_transformations: set[str] = <factory>) |
| `FloorPlanGenerationSpec` | dataclass/contract | `(floor: fpg_core.domain.floor_plan_spec.FloorSpec, rooms: tuple[fpg_core.domain.floor_plan_spec.RoomSpec, ...], room_relations: tuple[fpg_core.domain.floor_plan_spec.RoomRelationSpec, ...]) -> None` | FloorPlanGenerationSpec(floor: fpg_core.domain.floor_plan_spec.FloorSpec, rooms: tuple[fpg_core.domain.floor_plan_spec.RoomSpec, ...], room_relations: tuple[fpg_core.domain.floor_plan_spec.RoomRelationSpec, ...]) |
| `FloorPlanOpening` | dataclass/contract | `(id: fpg_core.domain.floor_plan.OpeningId, opening_type: fpg_core.domain.floor_plan.OpeningType, purpose: fpg_core.domain.floor_plan.OpeningPurpose, start: fpg_core.domain.geometry.Point, end: fpg_core.domain.geometry.Point, connected_room_ids: tuple[fpg_core.domain.floor_plan_spec.RoomId, ...] = ()) -> None` | FloorPlanOpening(id: fpg_core.domain.floor_plan.OpeningId, opening_type: fpg_core.domain.floor_plan.OpeningType, purpose: fpg_core.domain.floor_plan.OpeningPurpose, start: fpg_core.domain.geometry.Point, end: fpg_core.domain.geometry.Point, connected_room_ids: tuple[fpg_core.domain.floor_plan_spec.RoomId, ...] = ()) |
| `FloorPlanRoom` | dataclass/contract | `(id: fpg_core.domain.floor_plan_spec.RoomId, room_type: fpg_core.domain.floor_plan_spec.RoomType, name: str, boundary: fpg_core.domain.geometry.Polygon, role: fpg_core.domain.floor_plan.RoomRole = <RoomRole.STANDARD: 'standard'>, parent_room_id: Optional[fpg_core.domain.floor_plan_spec.RoomId] = None, metadata: fpg_core.domain.floor_plan.RoomMetadata = <factory>) -> None` | FloorPlanRoom(id: fpg_core.domain.floor_plan_spec.RoomId, room_type: fpg_core.domain.floor_plan_spec.RoomType, name: str, boundary: fpg_core.domain.geometry.Polygon, role: fpg_core.domain.floor_plan.RoomRole = <RoomRole.STANDARD: 'standard'>, parent_room_id: Optional[fpg_core.domain.floor_plan_spec.RoomId] = None, metadata: fpg_core.domain.floor_plan.RoomMetadata = <factory>) |
| `FloorSpec` | dataclass/contract | `(width: float, length: float) -> None` | FloorSpec(width: float, length: float) |
| `FloorWidthAlignment` | enum | `PARALLEL_TO_ENTRY_ROAD='parallel_to_entry_road'; PERPENDICULAR_TO_ENTRY_ROAD='perpendicular_to_entry_road'` | Documented in the corresponding feature/shared section. |
| `GridRoutingCostProfile` | dataclass/contract | `(empty_node_cost: 'float', traversable_hint_node_cost: 'float', turn_cost: 'float', perimeter_bias_max_cost: 'float') -> None` | Costs shared by orthogonal grid-routing features. |
| `FinalCirculation` | dataclass/contract | `(routes, hallways)` | Immutable final routes and retained hallway traffic. |
| `CirculationPathDetails` | dataclass/contract | `(rule_id, rule_name, traffic_class, destination_selection, allowed_transit_room_types, required_transit_room_types, required_transit_point_keys, importance_weight, source_point_key, source_room_id, source_room_type, destination_point_key, destination_room_id, destination_room_type, nodes, step_count, manhattan_step_count, detour_step_count, turn_count, manhattan_reference_cost, costs, path_efficiency_score, distance_policy=None)` | Route endpoints, path, traffic, weight and costs. |
| `RetainedHallwayTraffic` | dataclass/contract | `(point_key, room_id, hint_index, x, y, public_route_count, private_route_count, public_importance_weight, private_importance_weight, traffic_class)` | Traffic for a retained hallway. |
| `HallwayClassification` | dataclass/contract | `(room_id: 'RoomId', hint_index: 'int', traffic_class: 'HallwayTrafficClass') -> None` | Production-safe traffic classification for one hallway hint point. |
| `HallwayRoomCountRange` | dataclass/contract | `(maximum: 'int', minimum: 'int' = 1) -> None` | Allowed number of distinct hallway rooms in one candidate trial. |
| `HallwayTrafficClass` | enum | `PUBLIC='public'; PRIVATE='private'; MIXED='mixed'; UNCLASSIFIED='unclassified'; UNUSED='unused'` | Traffic role assigned to one hallway hint point. |
| `LandEdge` | dataclass/contract | `(index: 'int', source_edge_index: 'int', segment: 'Segment') -> None` | LandEdge(index: 'int', source_edge_index: 'int', segment: 'Segment') |
| `LandSide` | enum | `FRONT='front'; BACK='back'; LEFT='left'; RIGHT='right'` | Documented in the corresponding feature/shared section. |
| `MatchPolicy` | enum | `AND='and'; OR='or'` | Documented in the corresponding feature/shared section. |
| `NormalizedLand` | dataclass/contract | `(boundary: 'Polygon', edges: 'tuple[LandEdge, ...]', main_entry_road: 'RoadAttachment') -> None` | NormalizedLand(boundary: 'Polygon', edges: 'tuple[LandEdge, ...]', main_entry_road: 'RoadAttachment') |
| `OpeningId` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `OpeningPurpose` | enum | `ROOM_CONNECTION='room_connection'; MAIN_ENTRANCE='main_entrance'; SECONDARY_ENTRANCE='secondary_entrance'; DAYLIGHT='daylight'` | Documented in the corresponding feature/shared section. |
| `OpeningType` | enum | `DOOR='door'; WINDOW='window'` | Documented in the corresponding feature/shared section. |
| `Point` | dataclass/contract | `(x: 'float', y: 'float') -> None` | Point(x: 'float', y: 'float') |
| `Polygon` | dataclass/contract | `(points: 'tuple[Point, ...]') -> None` | Polygon(points: 'tuple[Point, ...]') |
| `RoadAttachment` | dataclass/contract | `(boundary_edge_index: 'int', role: 'RoadRole', road_type: 'RoadType') -> None` | RoadAttachment(boundary_edge_index: 'int', role: 'RoadRole', road_type: 'RoadType') |
| `RoadRole` | enum | `MAIN_ENTRY='main_entry'` | Documented in the corresponding feature/shared section. |
| `ResolvedCandidateGrid` | dataclass/contract | `(x_positions: 'tuple[Coordinate, ...]', y_positions: 'tuple[Coordinate, ...]') -> None` | Exact uniform candidate-location and orthogonal-routing grid. |
| `RoadType` | enum | `MAIN_ROAD='main_road'; PRIVATE_ROAD='private_road'` | Documented in the corresponding feature/shared section. |
| `RoomId` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `RoomMetadata` | dataclass/contract | `(source_room_ids: tuple[fpg_core.domain.floor_plan_spec.RoomId, ...] = (), applied_transformations: tuple[str, ...] = ()) -> None` | Typed post-solver provenance retained with a room. |
| `RoomRelationSpec` | dataclass/contract | `(source_room_id: fpg_core.domain.floor_plan_spec.RoomId, target_room_ids: tuple[fpg_core.domain.floor_plan_spec.RoomId, ...], match_policy: fpg_core.domain.floor_plan_spec.MatchPolicy, strength: fpg_core.domain.floor_plan_spec.ConstraintStrength) -> None` | RoomRelationSpec(source_room_id: fpg_core.domain.floor_plan_spec.RoomId, target_room_ids: tuple[fpg_core.domain.floor_plan_spec.RoomId, ...], match_policy: fpg_core.domain.floor_plan_spec.MatchPolicy, strength: fpg_core.domain.floor_plan_spec.ConstraintStrength) |
| `RoomRole` | enum | `STANDARD='standard'; SOLVER_PLACEHOLDER='solver_placeholder'` | Documented in the corresponding feature/shared section. |
| `RoomSizeSpec` | dataclass/contract | `(min_width: float, max_width: float, min_area: float, max_area: float, width_axis: fpg_core.domain.floor_plan_spec.RoomWidthAxis = <RoomWidthAxis.ANY: 'any'>) -> None` | RoomSizeSpec(min_width: float, max_width: float, min_area: float, max_area: float, width_axis: fpg_core.domain.floor_plan_spec.RoomWidthAxis = <RoomWidthAxis.ANY: 'any'>) |
| `RoomSpec` | dataclass/contract | `(id: fpg_core.domain.floor_plan_spec.RoomId, room_type: fpg_core.domain.floor_plan_spec.RoomType, name: str, size: fpg_core.domain.floor_plan_spec.RoomSizeSpec) -> None` | RoomSpec(id: fpg_core.domain.floor_plan_spec.RoomId, room_type: fpg_core.domain.floor_plan_spec.RoomType, name: str, size: fpg_core.domain.floor_plan_spec.RoomSizeSpec) |
| `RoomType` | enum | `BEDROOM='bedroom'; BATHROOM='bathroom'; ATTACHED_BATHROOM='attached_bathroom'; LIVING_ROOM='living_room'; KITCHEN='kitchen'; DINING_ROOM='dining_room'; HALLWAY='hallway'; VERANDA='veranda'; GARAGE='garage'` | Documented in the corresponding feature/shared section. |
| `RoomWidthAxis` | enum | `ANY='any'; X='x'; Y='y'` | Axis to which the room's width range applies. |
| `RouteCostBreakdown` | dataclass/contract | `(movement_cost: 'float', perimeter_bias_cost: 'float', turn_cost: 'float', traffic_conflict_cost: 'float', total_cost: 'float') -> None` | Cost components accumulated by one resolved circulation route. |
| `Segment` | dataclass/contract | `(start: 'Point', end: 'Point') -> None` | Segment(start: 'Point', end: 'Point') |
| `SetbackCalculationMode` | enum | `BASE_PLUS_ROAD_ADJUSTMENT='base_plus_road_adjustment'` | Documented in the corresponding feature/shared section. |
| `SetbackProfile` | dataclass/contract | `(name: 'str', status: 'str', description: 'str', calculation_mode: 'SetbackCalculationMode', base_setbacks: 'Mapping[LandSide, int]', road_adjustments: 'Mapping[RoadType, Mapping[LandSide, int]]') -> None` | SetbackProfile(name: 'str', status: 'str', description: 'str', calculation_mode: 'SetbackCalculationMode', base_setbacks: 'Mapping[LandSide, int]', road_adjustments: 'Mapping[RoadType, Mapping[LandSide, int]]') |
| `UsableLand` | dataclass/contract | `(boundary: 'Polygon', width: 'int', length: 'int', area: 'int', floor_width_alignment: 'FloorWidthAlignment', entry_road_edge_index: 'int') -> None` | UsableLand(boundary: 'Polygon', width: 'int', length: 'int', area: 'int', floor_width_alignment: 'FloorWidthAlignment', entry_road_edge_index: 'int') |
| `UsableLandConstraints` | dataclass/contract | `(minimum_width: 'int', minimum_length: 'int', search_resolution: 'int', maximum_sweep_lines: 'int') -> None` | UsableLandConstraints(minimum_width: 'int', minimum_length: 'int', search_resolution: 'int', maximum_sweep_lines: 'int') |
| `ValidationLimits` | dataclass/contract | `(minimum_vertex_count: 'int', maximum_vertex_count: 'int', maximum_absolute_coordinate: 'int') -> None` | ValidationLimits(minimum_vertex_count: 'int', maximum_vertex_count: 'int', maximum_absolute_coordinate: 'int') |


## API Versioning and Compatibility

`fpg-core` uses the package version as the public API version. Features do not receive independent API version numbers.

The repository is currently pre-1.0. Until `1.0.0`:

- PATCH releases (`0.x.y`) must not intentionally break documented public APIs.
- A MINOR release (`0.x.0`) may contain a deliberate breaking public API change, but the change must be recorded in `CHANGELOG.md`, the affected consumer documentation must be updated in the same change, and migration guidance must be provided.
- Internal implementation changes that do not alter documented public behavior do not require consumer migration notes.
- Deprecations should identify the replacement and the release in which removal may occur.

After `1.0.0`, use normal Semantic Versioning: MAJOR for breaking public API changes, MINOR for backward-compatible capabilities, and PATCH for backward-compatible fixes.

### Current metadata state

The checked-in `pyproject.toml` declares distribution version `0.2.0`, while `CHANGELOG.md` contains a `0.2.0` release section plus additional `Unreleased` changes and the source-checkout fallback in `fpg_core.__version__` is `0.2.0`. Consumer documentation in this directory therefore targets the **current source tree**, not a claim that all of these contracts are already published under the `0.2.0` distribution metadata. Before publishing a package release, synchronize the distribution version, changelog, and documentation target.

## Documentation Scope

The canonical consumer documentation set is:

- `docs/API_GUIDE.md` — package-wide conventions, shared contracts, compatibility, errors/statuses, and integration guidance.
- `docs/feature_documentations/<feature>.md` — one complete consumer document per public feature.

Internal architecture and feature notes under `docs/architecture/` and `docs/features/` explain design and maintenance rationale. The consumer guide and per-feature documents own supported API contracts.

Final circulation domain contracts: `CirculationPathDetails` records endpoint identities,
route nodes, importance, traffic class, reference cost and cost breakdown;
`RetainedHallwayTraffic` records retained point identity, classification and public
and private traffic weights; `FinalCirculation` groups their immutable tuples.
