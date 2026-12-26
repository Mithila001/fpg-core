# fpg-core Consumer API Guide

Supported package-wide contracts and shared types. Feature-specific calls, configuration, errors, and examples are in the [feature index](reference/README.md). This guide targets the current source tree, including unreleased changes; package metadata is not a claim of publication.

## Package Overview

`fpg-core` 0.3.0 is a synchronous Python library of typed domain contracts and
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

- Distribution name/version: `fpg-core` `0.3.0` from `pyproject.toml`.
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
| `numpy` | `>=2.0` | numerical array support for airflow features |
| `shapely` | `>=2.0` | geometry validation, transformation, and scoring |

The package version fallback in an uninstalled source checkout is `0.3.0`; installed
distributions report their metadata version. Consumers should use distribution
metadata as authoritative and should not infer compatibility from the fallback.

## Public Import Conventions

Use `fpg_core.<feature>` for feature operations and feature-owned contracts. Use
`fpg_core.domain` for canonical shared geometry, land, grid, generation-specification,
floor-plan, execution, ID, and enum contracts. The package root intentionally exports
only version/configuration conveniences. Implementation submodules are not preferred
consumer imports unless a feature section explicitly identifies a compatibility
surface.

Optional package-wide aggregation is documented in [shared contracts](reference/shared_contracts.md#package-wide-aggregate-configuration).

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

## Execution Envelopes

Features returning `FeatureExecution[TResult, TDetails]` return `result`,
`details`, and `metadata`. `metadata` is
`ExecutionMetadata(include_details: bool, duration_seconds: float)`. The
`include_details` argument controls collection of optional diagnostics and detail
payloads; it does not change the result type. Candidate Scoring returns its scoring
result directly and uses the same boolean to control evaluator detail collection.
`details` is `None` when `include_details=False`; it contains feature-specific
diagnostics when enabled. `metadata` always records the flag and elapsed time.

Returned failure statuses are normal results and are distinct from raised validation,
configuration, registry, and processing exceptions. Each feature section identifies
which mechanism it uses.

## Generation Defaults

`default_generation_document()` returns a fresh document loaded from the packaged
`generation_defaults.toml` resource. Promoted computational settings follow the
active P-03-A `research-default` profile after room sizing compilation: initial,
refinement A, and refinement B solver limits are 3, 5, and 4 seconds; opening
generation is limited to 5 seconds. P-03-A's 20-second initial limit is a consumer
execution override and is not part of the Core default. The authored document
contains preprocessing, constraint, post-processing, evaluation, opening and
ventilation settings. `compiled_generation_document()` resolves derived sizing
and cross-stage values. Consumers own orchestration budgets and retries.

`compiled_generation_document(document)` compiles a fresh copy of an authored
document, including room sizing and cross-stage dimensional requirements.
`decode_fpg_core_config(document, buildable_space=...)` converts an edited
authored generation document into validated typed Core settings; the
buildable-space policy is required because it belongs to the consumer.
`default_fpg_core_config_document(buildable_space, ...)` returns a fresh,
complete snapshot of effective aggregate settings, including candidate scoring,
quantities, ventilation, metrics, and wall analysis. Candidate circulation is
`None` unless the consumer supplies a policy. `configuration_to_document(config)`
serializes that snapshot, and `decode_fpg_core_config_snapshot(document)` restores
it. `decode_fpg_core_config` also recognizes snapshots by their `schema_version`;
the two document contracts remain distinct because authored generation policies
contain values that are compiled into derived settings. `decode_configuration_document`
supports typed feature configs and delegates `FpgCoreConfig` snapshots to the
aggregate decoder. Documents use JSON-compatible dictionaries, arrays, scalar
values, and enum string values; unknown or malformed fields are rejected.

```python
from fpg_core import (
    decode_fpg_core_config_snapshot,
    default_fpg_core_config_document,
)

document = default_fpg_core_config_document(buildable_space)
document["candidate_search"]["trial_count"] = 80
config = decode_fpg_core_config_snapshot(document)
```

The generic decoder rejects models with `Any`-typed settings because those need
their feature registry decoder to restore setting types. Feature-specific
configuration decoders remain the preferred way to customize a single feature.

Core also packages the P-03-A Full and Average room requirement documents; see
the [requirement document reference](reference/requirements.md).
`available_requirement_presets()` returns their names, `requirement_document(name)`
returns a fresh editable document, and `requirement_preset(name)` returns the
validated `PreprocessingRequest`. Consumers can edit the document or pass their
own document to `decode_requirement_document`; the room inventory is represented
by one entry per requested room, so changing the list changes room counts. The
optional `size` value applies to rooms that do not specify `requested_size`.
Floor limits and room dimensions use project units; the ratio is width divided by
length. Unsupported room types, fields, ranges, and room counts raise validation
errors instead of being silently replaced.

## Feature Documentation Index

| Feature | Consumer document | Preferred operation |
|---|---|---|
| Buildable Land | [buildable_land.md](reference/buildable_land.md) | `calculate_buildable_land` |
| Usable Land | [usable_land.md](reference/usable_land.md) | `find_usable_land` |
| Floor Plan Preprocessing | [floor_plan_preprocessing.md](reference/floor_plan_preprocessing.md) | `prepare_generation_input` |
| Candidate Search | [candidate_search.md](reference/candidate_search.md) | `search_candidates` |
| Candidate Circulation | [candidate_circulation.md](reference/candidate_circulation.md) | `refine_candidate_circulation` |
| Candidate Scoring | [candidate_scoring.md](reference/candidate_scoring.md) | `evaluate_candidate` |
| Floor Plan Solver | [floor_plan_solver.md](reference/floor_plan_solver.md) | `generate_floor_plan`, `analyze_infeasibility` |
| Floor Plan Post-Processing | [floor_plan_post_processing.md](reference/floor_plan_post_processing.md) | `post_process_floor_plan` |
| Floor Plan Openings | [floor_plan_openings.md](reference/floor_plan_openings.md) | `generate_openings` |
| Floor Plan Ventilation | [floor_plan_ventilation.md](reference/floor_plan_ventilation.md) | `prepare_airflow_network` |
| Geometry Analysis | [geometry_analysis.md](reference/geometry_analysis.md) | `detect_recesses`, `detect_voids`, `WalkingNavigation` |
| Floor Plan Scoring | [floor_plan_scoring.md](reference/floor_plan_scoring.md) | `score_floor_plan` |
| Floor Plan Quantities | [floor_plan_quantities.md](reference/floor_plan_quantities.md) | `calculate_quantities` |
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

Shared domain types and ownership are documented in [shared contracts](reference/shared_contracts.md).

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
| Floor Plan Solver | `DEFAULT_PROFILES`; three named constants | packaged generation defaults: `initial_generation` 3 s, `refinement_a` 5 s, `refinement_b` 4 s; initial uses optional candidate hints, refinements require an existing plan. All use coordinate scale 1 and have the configured hard/soft rules documented in the [solver reference](reference/floor_plan_solver.md). |
| Post-Processing | `INITIAL_GENERATION_PROFILE` | packaged processor order, numeric tolerance/grid, room-type policies and opening rejection behavior are documented in the [post-processing reference](reference/floor_plan_post_processing.md). |
| Openings | `DEFAULT_OPENING_CONFIG` / `DEFAULT_OPENING_PROFILE` | packaged name `ma1-openings-v2`; features `interior_doors`, `exterior_doors`, `windows`; room access, entrance, connection and placement policies; 5 s, one worker, seed 0 |
| Floor Plan Scoring | `DEFAULT_FLOOR_PLAN_SCORING_CONFIG` / `DEFAULT_SCORING_PROFILE` | critical group: geometry integrity, enclosed voids, inward recess, each threshold 100; functional group: room size consistency, room relationship quality, floor traffic quality, living room balance, and bedroom quality. Natural ventilation is registered but remains opt-in; see the [scoring reference](reference/floor_plan_scoring.md#natural-ventilation-evaluator) |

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
The principal migration changes recorded for 0.3.0 are:

| Previous use | Current use |
|---|---|
| Feature calls with `ExecutionMode` | Pass `include_details=True` to collect details; metadata records that boolean. |
| `FloorPlanSolveRequest(profile=...)` | Use `FloorPlanSolveRequest(..., config=...)`; `FloorPlanSolveResult.profile_name` remains. |
| Post-processing coupled to solver config | Supply the shared generation specification and independent post-processing config. |
| Named legacy exposure constraint settings | Use the generic exposure constraint with explicit `rules`; retired keys/settings are rejected. |
| Consumer-owned saved profiles assumed to load in Core | Core exposes typed configs and documents, not saved-profile migration or persistence. Validate/recreate consumer-owned profiles against current public contracts. |

See the feature contract for exact inputs and errors before changing saved
consumer configuration. Core does not automatically migrate consumer profiles.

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

Public root and domain exports are listed in [shared contracts](reference/shared_contracts.md#shared-public-export-inventory).

## API Versioning and Compatibility

`fpg-core` uses the package version as the public API version. Features do not receive independent API version numbers.

The repository is currently pre-1.0. Until `1.0.0`:

- PATCH releases (`0.x.y`) must not intentionally break documented public APIs.
- A MINOR release (`0.x.0`) may contain a deliberate breaking public API change, but the change must be recorded in `CHANGELOG.md`, the affected consumer documentation must be updated in the same change, and migration guidance must be provided.
- Internal implementation changes that do not alter documented public behavior do not require consumer migration notes.
- Deprecations should identify the replacement and the release in which removal may occur.

After `1.0.0`, use normal Semantic Versioning: MAJOR for breaking public API changes, MINOR for backward-compatible capabilities, and PATCH for backward-compatible fixes.

### Current metadata state

The checked-in `pyproject.toml` and source-checkout fallback declare version `0.3.0`. The changelog also contains unreleased changes. Consumer documentation targets the **current source tree**, not a claim that this version has been published.

## Documentation Scope

The canonical consumer documentation set is:

- `docs/API_GUIDE.md` — package-wide conventions, shared contracts, compatibility, errors/statuses, and integration guidance.
- `docs/reference/<feature>.md` — one complete consumer document per public feature.

Internal architecture and feature notes under `docs/architecture/` and `docs/features/` explain design and maintenance rationale. The consumer guide and per-feature documents own supported API contracts.

Final circulation domain contracts: `CirculationPathDetails` records endpoint identities,
route nodes, importance, traffic class, reference cost and cost breakdown;
`RetainedHallwayTraffic` records retained point identity, classification and public
and private traffic weights; `FinalCirculation` groups their immutable tuples.
