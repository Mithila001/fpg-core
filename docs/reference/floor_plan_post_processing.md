# Floor Plan Post-Processing

> **Consumer documentation.** Package-wide conventions, execution envelopes, units, and versioning are in the [consumer guide](../API_GUIDE.md); shared domain contracts are in [shared contracts](shared_contracts.md). Implementation rationale is maintained in the internal architecture and feature notes. Examples that reference `example_*` values use the [reusable example fixtures](../API_GUIDE.md#reusable-example-fixtures).

## Purpose

Applies an ordered profile of geometry transformations to one solved floor plan, with
validation and rollback around every processor. Use it when a consumer needs the
built-in initial-generation cleanup or an explicitly registered custom processor
profile.

## Public API

```python
post_process_floor_plan(
    request: PostProcessingRequest,
    *, registry: ProcessorRegistry | None = None,
    include_details: bool = False,
) -> PostProcessingExecution
```

The feature root exports the request/config/result/execution/detail contracts,
processor extension contracts and registry, statuses, `NumericPolicy`,
`INITIAL_GENERATION_PROFILE`, and `create_default_registry()`.
It also exports every built-in processor configuration class.

## Inputs

`PostProcessingRequest(floor_plan, config, specification=None)`. The plan boundary
and room polygons must be canonical, rooms must have unique IDs and names, standard
rooms may not overlap or leave the floor, parent/redirect/opening references must be
valid, and identity redirects must be acyclic. The specification is optional context
for processors. Wall extension requires the room specification, not the solver
configuration. Geometry-changing grid snapping rejects changes it cannot protect.
Post-processing does not inherit or revalidate solver constraints.

## Configuration

- `FloorPlanPostProcessingConfig(name, processors, numeric=NumericPolicy(),
  reject_existing_openings=True)`. `PostProcessingProfile` is a compatibility alias.
- `NumericPolicy(tolerance=1e-6, grid_size=1.0)` requires positive values. Tolerance
  controls geometric comparisons/validation; grid size is the default snap interval.
- Each `ProcessorUse(processor_id, config, required=False,
  validate_after=False)` must resolve in the registry, use the processor's exact
  config type, appear once, and follow prerequisites. A required failure terminates
  the profile; `validate_after` checks the mutated plan immediately.
- The built-in profile uses `remove_placeholder_rooms`, `grid_snap`,
  `veranda_expansion`, `wall_extension`, `exterior_boundary_regularization`,
  `hallway_merge`, and `rectilinear_simplification` in that order.
  It rejects plans that already contain
  openings; `remove_placeholder_rooms` and `grid_snap` are required and validated.
- `PlaceholderRemovalConfig` and `RectilinearSimplificationConfig` have no tuning.
  `VerandaExpansionConfig(enabled=True, max_area_excess=0.05,
  max_width_excess=0.05, min_expansion_width=10)` controls the separate
  `veranda_expansion` processor. It extends the veranda along an existing
  living-room wall, preserving its end cross-section and stopping at that wall's
  endpoints, room obstacles, the floor boundary, or specification limits. The
  minimum is the transverse width of each contiguous veranda section, measured
  perpendicular to expansion; it does not limit expansion distance. By default,
  sections narrower than 10 project units are skipped. The excess settings are
  fractions above the specified maxima. It needs a room specification and can be
  disabled independently of wall repair.
  Where the veranda reaches a living-room corner, it can also extend around
  that corner along the adjoining wall using the available veranda section.
  Expansion chooses the furthest valid endpoint on the effective numeric grid.
  After successful grid snapping, every subsequent processor must preserve grid
  alignment of floor and room vertices, even when `validate_after` is false.
  A violation triggers the normal processor rollback. A snap grid override
  becomes the effective grid for subsequent processors.
- `HallwayMergeConfig(minimum_shared_wall=10)` sets the minimum shared project-unit
  wall for merging hallway rooms. `GridSnapConfig(grid_size=None)` uses the profile's
  numeric grid when `None`, otherwise a positive per-processor grid size.
- `WallExtensionConfig` uses `WallExtensionRule(room_type, max_distance, flexibility=0.5)` for eligible
  room types. Defaults are veranda 40, living room 20, kitchen 10, hallway 50 and
  bedroom 10 units. Directional `ExteriorStepPolicy` defaults are left/right
  `(10, 10, 2)`, back `(8, 8, 3)` and front `(5, 5, 4)`: shallow-offset threshold,
  short intermediate wall threshold and preferred local cluster step count.
  Recess discovery is independent of required classification. `max_recess_ratio=0`
  includes all detected positive-depth recesses in discovery; `required_recess_ratio=1`
  sets the Core required depth/width threshold (MA1 uses 0.75). The nesting/branching
  threshold remains 1. `repair_optional_recesses=False` leaves acceptable recesses
  unfilled; enabling it permits optional improvement after required attempts.
  Minimum pocket area is 1 square unit.
  Contact and residual edge minimums are 3 and 1 units; ordinary extension width and
  depth are 3 and 1. Normal partial extension depth is at most 0.75 times attachment
  width; shallow additions (depth at most the minimum extension width) need not
  meet the proportional wall coverage minimum. Hallway attachments must be at
  least as wide as the original corridor; equal-width extensions/branches can
  extend up to the hallway rule's distance, while wider strips are limited by
  `hallway_max_widening_width=40` and `hallway_max_widening_depth=10`.
  Area and width excess default to 0.05 of
  the original specification maximum; zero enforces the original limit. Repair is
  bounded by 20 iterations, `max_round_candidate_evaluations=1000` per round,
  and `max_candidate_evaluations=4000` across the process.
  `micro_repair_max_depth=2` (project units) and
  `micro_repair_max_relative_area=0.10` classify shallow additions covering no
  more than 10% of the current room's area as micro-repairs. The attachment
  must also satisfy the configured depth-to-width ratio.

Wall extension v8 replaces the sampled candidate search with greedy target-driven
directional expansion. Required pockets, unacceptable recess sections and local
exterior steps precede optional recesses. Complex regions are partitioned into
exact rectangular sections. Walls are ordered by full original-wall availability
(FWA), calculated room flexibility, contact length and stable geometry/identity.
Each wall proposes a bounded maximum directional rectangle and at most a shallow
local adjustment per span; hallway spans can use the original corridor width or
bounded widening. There is no old-search fallback or combinatorial backtracking.

The processor constructs a temporary transaction with at most two participating
rooms and one patch per room. It preserves cumulative extensions against original
walls, all shape and size safeguards and existing shared-wall contacts. A complete
transaction must resolve its required subtarget, without creating or worsening
required defects or their recess severity. Optional repairs must improve the
optional target without degrading required defects. Acceptable remaining empty
space does not invalidate a repair. Required targets receive up to three
transactions with distinct starting walls in FWA/FS order; optional targets
retain one attempt. The first valid transaction is committed, and classification
is refreshed after each commit. No combinatorial backtracking is performed.
Shape and micro-repair scores are
retained as diagnostics, not used for the former best-of-round ranking.

The existing per-round and overall evaluation budgets now count local patch
checks rather than exhaustive sampled transactions. Whole-footprint analyses
and attempted transactions have separate counters. Recess analysis, opposite
silhouette probes, original geometry and current-state contact reuse are retained.
Local-only failures are reused while the target and the geometry of contacting
rooms and their neighbors are unchanged. Failures involving full-footprint
classification are not cached across commits. A connected unoccupied remainder
of an enclosed pocket that is safely above the configured minimum pocket area
can be rejected before full analysis; recesses and ambiguous pocket cases still
undergo full validation. Diagnostics separately count transaction retries,
unchanged local failures skipped, and early pocket rejections.
The greedy policy may miss repairs; budget exhaustion does not prove infeasibility.

Post-processing checks room dimensions and area from the shared specification,
using its own configured excess allowances. It preserves existing room geometry
and shared-wall contacts, but permits new contacts. Hallway repair uses its own
corridor strip policy rather than bounding-box width limits; area and extension
count limits still apply. Solver aspect ratios, bathroom pairing, exposure,
setbacks and hallway constraint settings are not inherited. Final opening
generation and scoring independently assess the resulting plan.
Directional rectangles follow exact contact and target bounds on the existing
numeric grid, so the search is not exhaustive. A grid snap that
changes the floor boundary, removes room area, lacks required room specifications,
or cannot prove applicable protections is rolled back. Because the built-in snap is
required, its failure stops the pipeline.

## Recommended values

Use `INITIAL_GENERATION_PROFILE` for the solver's initial output. Its numeric defaults
(`1e-6`, `1.0`) are the implementation-backed baseline. Custom processor tuning is
extension-specific; do not alter ordering without satisfying declared prerequisites.

## Outputs

`PostProcessingExecution` is
`FeatureExecution[PostProcessingResult, PostProcessingDetails]`. Result has
`SUCCESS`/`FAILED`, the current/restored `floor_plan`, and optional
`ProcessingFailure(code, message, processor_id)`. `include_details=True` details contain ordered
`ProcessorExecution`s with status, duration milliseconds, rollback flag, outcome,
affected IDs, redirects, metrics, or failure. A successful `CHANGED` execution
also carries an independent `floor_plan_snapshot` captured after applicable
validation. Unchanged, skipped, failed, and rolled-back executions do not carry a
snapshot. This field is optional and is absent from production-mode details.

## Errors / failure conditions

Expected request, configuration, validation, and processor failures are normally
captured in a `FAILED` result. Required failures stop; optional failures are rolled
back and later independent processors may run. A failed prerequisite causes a skip.
Severe rollback failure also returns failure. A non-`include_details` mode raises
`TypeError`. Exception classes used by custom processors are importable from
`fpg_core.floor_plan_post_processing.exceptions`.

## Usage example

```python
from fpg_core.floor_plan_post_processing import (
    INITIAL_GENERATION_PROFILE,
    PipelineStatus,
    PostProcessingRequest,
    post_process_floor_plan,
)

execution = post_process_floor_plan(
    PostProcessingRequest(
        floor_plan=example_floor_plan,
        config=INITIAL_GENERATION_PROFILE,
        specification=example_specification,
    )
)
if execution.result.status is not PipelineStatus.SUCCESS:
    raise RuntimeError(execution.result.failure)
processed_plan = execution.result.floor_plan
```

For an actual solved plan, replace `SOLVER_PROFILE` with the effective configuration
used by its final successful solve or refinement.

## Important behavioral notes

The supplied `FloorPlan` is the mutable working object; successful changes are
observable through the original object. A failing processor restores its snapshot.
Run geometry-changing profiles before openings unless the profile explicitly permits
and preserves existing openings.


## Warnings / diagnostics

Post-processing uses structured processor outcomes rather than a separate warning list. A processor may report `CHANGED`, `NO_CHANGE`, `NOT_APPLICABLE`, `FAILED`, or `SKIPPED`; pipeline success/failure is reported separately by `PipelineStatus`. In ``include_details=True``, `PostProcessingDetails.executions` records each processor's status, duration, rollback flag, outcome, and optional failure. Wall-extension outcomes include typed `RepairDiagnostic` records with problem/candidate bounds and rejection reasons. ``include_details=False`` omits that execution trace.

## Public Export Inventory

### `fpg_core.floor_plan_post_processing` exports (32)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `ExteriorStepPolicy` | dataclass/contract | `direction, minimum_depth, minimum_segment_length, preferred_max_steps` | Directional exterior consistency thresholds. |
| `RepairDiagnostic` | dataclass/contract | `kind, room_id, bounds, detail, geometry, associated_room_ids, shared_walls, metrics` | Debug repair finding or candidate. |
| `ConfigurationError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `FloorPlanPostProcessingConfig` | dataclass/contract | `(name: 'str', processors: 'tuple[ProcessorUse, ...]', numeric: 'NumericPolicy' = <factory>, reject_existing_openings: 'bool' = True) -> None` | Complete reusable configuration for floor-plan post-processing. |
| `FloorPlanProcessor` | class/interface/registry | `()` | Documented in the corresponding feature/shared section. |
| `GridSnapConfig` | dataclass/contract | `(grid_size: 'float \| None' = None) -> None` | GridSnapConfig(grid_size: 'float \| None' = None) |
| `HallwayMergeConfig` | dataclass/contract | `(minimum_shared_wall: 'float' = 10.0) -> None` | HallwayMergeConfig(minimum_shared_wall: 'float' = 10.0) |
| `INITIAL_GENERATION_PROFILE` | dataclass/contract | `constructor has no separately inspectable signature` | Complete reusable configuration for floor-plan post-processing. |
| `NumericPolicy` | dataclass/contract | `(tolerance: 'float' = 1e-06, grid_size: 'float' = 1.0) -> None` | Numerical tolerances and grid settings used by the pipeline. |
| `PipelineStatus` | enum | `SUCCESS='success'; FAILED='failed'` | Documented in the corresponding feature/shared section. |
| `PlaceholderRemovalConfig` | dataclass/contract | `() -> None` | PlaceholderRemovalConfig() |
| `PostProcessingContext` | dataclass/contract | `(include_details: 'bool', specification: 'FloorPlanGenerationSpec \| None', floor_boundary: 'Polygon', numeric: 'NumericPolicy', profile_name: 'str') -> None` | Processor execution context. |
| `PostProcessingDetails` | dataclass/contract | `(executions: 'tuple[ProcessorExecution, ...]') -> None` | PostProcessingDetails(executions: 'tuple[ProcessorExecution, ...]') |
| `PostProcessingError` | exception | `constructor has no separately inspectable signature` | Base error for the standalone post-processing component. |
| `PostProcessingExecution` | constant/type alias | `_GenericAlias instance` | Documented in the corresponding feature/shared section. |
| `PostProcessingProfile` | dataclass/contract | `(name: 'str', processors: 'tuple[ProcessorUse, ...]', numeric: 'NumericPolicy' = <factory>, reject_existing_openings: 'bool' = True) -> None` | Complete reusable configuration for floor-plan post-processing. |
| `PostProcessingRequest` | dataclass/contract | `(floor_plan: 'FloorPlan', config: 'FloorPlanPostProcessingConfig', specification: 'FloorPlanGenerationSpec \| None' = None) -> None` | Processing input for one post-processing execution. |
| `PostProcessingResult` | dataclass/contract | `(status: 'PipelineStatus', floor_plan: 'FloorPlan', failure: 'ProcessingFailure \| None' = None) -> None` | PostProcessingResult(status: 'PipelineStatus', floor_plan: 'FloorPlan', failure: 'ProcessingFailure \| None' = None) |
| `ProcessingFailure` | dataclass/contract | `(code: 'str', message: 'str', processor_id: 'str \| None' = None) -> None` | ProcessingFailure(code: 'str', message: 'str', processor_id: 'str \| None' = None) |
| `ProcessorError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `ProcessorExecution` | dataclass/contract | `(processor_id: 'str', status: 'ProcessorStatus', duration_ms: 'float', rolled_back: 'bool' = False, outcome: 'ProcessorOutcome \| None' = None, failure: 'ProcessingFailure \| None' = None) -> None` | ProcessorExecution(processor_id: 'str', status: 'ProcessorStatus', duration_ms: 'float', rolled_back: 'bool' = False, outcome: 'ProcessorOutcome \| None' = None, failure: 'ProcessingFailure \| None' = None) |
| `ProcessorOutcome` | dataclass/contract | `status, message, affected_room_ids, identity_redirects, metrics, diagnostics` | See feature contract above. |
| `ProcessorRegistry` | class/interface/registry | `(processors: 'Iterable[FloorPlanProcessor]' = ()) -> 'None'` | Documented in the corresponding feature/shared section. |
| `ProcessorStatus` | enum | `CHANGED='changed'; NO_CHANGE='no_change'; NOT_APPLICABLE='not_applicable'; FAILED='failed'; SKIPPED='skipped'` | Documented in the corresponding feature/shared section. |
| `ProcessorUse` | dataclass/contract | `(processor_id: 'str', config: 'object', required: 'bool' = False, validate_after: 'bool' = False) -> None` | Configuration for one processor in the ordered pipeline. |
| `RectilinearSimplificationConfig` | dataclass/contract | `() -> None` | RectilinearSimplificationConfig() |
| `RollbackError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `ValidationError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `VerandaExpansionConfig` | dataclass/contract | `enabled, max_area_excess, max_width_excess` | Veranda expansion settings; see Configuration above. |
| `WallExtensionConfig` | dataclass/contract | `rules, exterior_steps, max_recess_ratio, max_recess_levels, min_pocket_area, min_contact_length, min_residual_edge, min_extension_width, min_extension_depth, hallway_min_extension_width, hallway_min_extension_depth, max_area_excess, max_width_excess, max_iterations, max_candidate_evaluations, transformation_version, max_extensions_per_room, max_relative_area_growth, max_partial_depth_to_width, min_partial_wall_coverage, max_central_depth_fraction, hallway_max_widening_width, hallway_max_widening_depth, max_round_candidate_evaluations, micro_repair_max_depth, micro_repair_max_relative_area, required_recess_ratio, repair_optional_recesses` | Defaults and semantics are described in Configuration above. |
| `WallExtensionRule` | dataclass/contract | `room_type, max_distance, flexibility` | See feature contract above. |
| `create_default_registry` | function | `create_default_registry() -> 'ProcessorRegistry'` | Documented in the corresponding feature/shared section. |
| `post_process_floor_plan` | function | `post_process_floor_plan(request: 'PostProcessingRequest', *, registry: 'ProcessorRegistry \| None' = None, include_details: 'bool' = False) -> 'PostProcessingExecution'` | Run one configured post-processing pipeline on a typed floor plan. |

## API Compatibility

This document targets the current repository source tree, including entries listed as `Unreleased` in `CHANGELOG.md`. Package-wide release/version rules and the current metadata state are documented in [API_GUIDE.md](../API_GUIDE.md#api-versioning-and-compatibility).
