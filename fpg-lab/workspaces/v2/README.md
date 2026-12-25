# Workspace V2

V2 hosts [P-03-A](experiments/p_series/p03a/README.md), an independent copy of
MA2's generation and evaluation baseline, and [V-01-A](experiments/v_series/v01a/README.md),
a Three.js playground for saved P-03-A results. Its [manifest](workspace.toml)
records the official origin `1700e9a128b5ecaf615a20c6c3642231931a9da0`
(Core 0.2.0). The V2 Core hallway connectivity constraint also permits one
intermediate hallway between a hallway and its anchor, while each active
hallway must still connect directly to a destination room. The configured
room types and minimum shared-wall overlap apply to both connections.
The `aspect_ratio` hard constraint accepts `special_dimensions`, containing
`garage_minimum_length`, `veranda_ratio` (`min_ratio` and `max_ratio`, both
at least 1), and optional boolean `side_exposure`. The veranda ratio applies
to its longer and shorter sides in either orientation. When side exposure is
enabled, a vertically oriented veranda must expose a left or right side.

P03A keeps the MA2 profile document keys to preserve effective configuration.
V2 owns those documents and the compatible code that reads them. It has its
own local state and run history.

Use `prepare_refinement_request(spec, plan)` to seed refinement with
the solved plan and make its room inventory fixed. It removes unselected
hallways and their relationship references while retaining other room IDs.

In the V2 solver, mandatory room width, length and area variables use the
prepared minimum and maximum bounds. Optional hallway dimensions and area use
zero or the corresponding positive range; an absent hallway has zero position,
dimensions, area and end coordinates. Hallway count and optional interval
constraints still govern selection and overlap. For a fixed width axis, that
axis's maximum also includes the prepared maximum width; flexible-axis rooms
retain the either-axis width rule.
The solver also intersects each dimension with bounds implied by the prepared
area range and the other dimension's effective limits. This keeps all existing
room requirements and leaves the prepared room data unchanged.
Shared geometry uses mandatory room positions directly for the frontmost wall,
and skips adjacency dimension checks already guaranteed for present rooms by
their effective minimum dimensions. Boolean OR uses a constant for no inputs
and the input itself for one. The front-wall setback constraint already reuses
one frontmost-wall calculation across its rules, so it needs no extra cache.
Position domains end at the floor span minus the effective minimum room
dimension, rounded down to the position grid. Endpoint domains start at that
minimum dimension and end at the floor boundary; optional room endpoints also
include zero for absence. The existing endpoint equations enforce containment.
Zoning shares identical room-center comparisons and omits outside-grid
alternatives that containment makes impossible. Hard exposure rules enforce
qualifications directly; soft exposure rules retain their reified scoring.
Soft shared-wall rules reuse each side's absence literal across wall groups and
reuse a single group penalty directly.

Hallway parallel-overlap rules reuse each hallway's orientation and apply one
guarded cap per orientation pair. Exact bathroom-pair edge equalities use
direct reification. Single-room area extrema reuse the room area, and soft
relations use the negated satisfaction literal for mandatory sources.

Two attached-bathroom pairing cases remain for a separate correctness review:
custom overlap requirements larger than a participating dimension can make
contained intervals appear to share enough wall, and overlapping configured
room-type lists can allow a room to pair with itself. Bundled bedroom and
attached-bathroom dimensions avoid the first case at the default overlap.

Each initial, refinement A and refinement B configuration independently sets
`preparation.coordinate_step` in integer solver units. Room positions and
dimensions use that grid: dimensional minima round up and maxima round down,
including the fixed-axis limit. A mandatory room with no grid value is
infeasible; an optional room with no such value can only be absent. Area keeps
its prepared bounds and remains the product of dimensions, without direct grid
rounding. Seed position and dimension hints use the receiving stage's grid and
variable domains, choosing the nearest valid value and the lower value on a tie.
Hints remain advisory and configured seed tolerances retain their original
bounds. The coordinate step applies to solver variables, not post-processing,
opening generation, evaluation or canonical domain types.


The authoritative generation defaults live in
[`generation_defaults.toml`](core/fpg_core/generation_defaults.toml). Core
owns the preprocessing, solver, post-processing, opening and evaluation
profiles. P-03-A owns requirement presets, profile editing and persistence,
hallway selection modes, retries, refinement rounds, and result inspection.
Consumers load the bundled generation document through `fpg_core.default_generation_document`; the compiled document and sizing compilers are exposed through the root and preprocessing feature APIs. Scoring configuration decoding and the generation scoring preset are exposed through `fpg_core.floor_plan_scoring`.
See the [P-03-A manual verification procedure](experiments/p_series/p03a/README.md#manual-verification-in-test-mode).

Shared room-boundary topology is exposed by `fpg_core.geometry_analysis.analyze_wall_topology` and returns the canonical wall contracts from `fpg_core.domain`. Its `WallAnalysisConfig` contains only `coordinate_scale` (default 10, the numeric quantization multiplier) and `tolerance`; architectural unit conversion remains consumer-owned. Opening generation adapts these settings from its existing geometry config.
Physical opening-to-wall matching is exposed by `fpg_core.geometry_analysis.matching_walls_for_opening` and checks room ownership separately from opening-generation eligibility. Quantities and ventilation keep their own matching tolerances and error handling.
The same feature exposes `exterior_profiles` for batched directional silhouette measurements used by post-processing.
The initial post-processing profile also runs `exterior_boundary_regularization`
after wall extension. It aligns neighboring exterior segments within configured
offset and per-room movement allowances, using the existing grid and original
occupied extents.

The V2 snapshot also exposes `fpg_core.floor_plan_quantities.derive_physical_geometry`
for deriving centered wall footprints, room-facing wall faces, opening extents,
net room floor geometry and the occupied building footprint from a completed
`FloorPlan`. Horizontal dimensions use project units at 10 units per metre;
vertical dimensions use metres. Configuration defaults and constraints are
defined by `FloorPlanQuantitiesConfig`. The returned
`PhysicalFloorPlanGeometry.coordinate_scale` reports the topology quantization
scale used by its wall coordinates. The call does not modify the input and
raises `FloorPlanQuantityError` when an opening cannot be matched uniquely to a
wall. Opening matching uses physical wall geometry and room membership, without
enforcing opening-generation eligibility policies. `measure_architecture(floor_plan, geometry, config)` returns floor-area
summaries, interior and exterior wall surfaces, and one opening-schedule entry
per physical opening. Areas and opening dimensions are in square metres and
metres. `measure_wall_surfaces` accepts a vertical interval in metres and
deducts only the intersecting portions of associated openings;
`measure_interior_wall_lengths` reports interior-facing floor-level lengths
with door and cased-opening deductions. The final stateless entry point is:

```python
from fpg_core.floor_plan_quantities import (
    DEFAULT_QUANTITIES_CONFIG,
    FloorPlanQuantityRequest,
    calculate_quantities,
)
from fpg_core.geometry_analysis import WallAnalysisConfig

execution = calculate_quantities(
    FloorPlanQuantityRequest(completed_floor_plan),
    config=DEFAULT_QUANTITIES_CONFIG,
    wall_analysis_config=WallAnalysisConfig(),
    include_details=False,
)
result = execution.result
```

`FloorPlanQuantitiesConfig` keeps separate `general_floor_tile_wastage`,
`bathroom_floor_tile_wastage` and `bathroom_wall_tile_wastage` values (each
defaulting to 0.10 and limited to 0.0–0.25), plus independent
`skirting_wastage`. Standard and bathroom window sill heights must be at least
0.3 m and 0.6 m respectively so window openings do not create floor passages.

The result contains physical geometry, architectural measurements and fixed
material groups. Floor tile quantities aggregate each room group before
rounding tile counts and apply area-based wastage. Bathroom wall tiles use
interior bathroom faces through the configured tiling height. Skirting uses
general-room interior face lengths after floor-level opening deductions; its
metre values also expose feet conversions.

## Shared V2 execution and configuration contracts

V2 substantial feature operations use `FeatureExecution(result, details,
metadata)`. Details may be `None`; `ExecutionMetadata` records `include_details`
and duration in seconds. Candidate scoring, quantity calculation, ventilation
network preparation and ventilation analysis return this envelope. Lightweight
geometry measurements keep their direct typed returns. `ExecutionMode` is not
part of the V2 Core contract.

V2 shared errors are exported from `fpg_core`: `CoreError`, `InvalidInputError`,
`InvalidConfigurationError`, and `ExecutionError`. Existing feature errors remain
catchable by their specific classes and by the shared base/category that applies.

`FpgCoreConfig` is still optional and feature operations still receive only their
own configuration. It now has slots for candidate circulation, quantity, and
ventilation configurations, plus the shared wall-analysis settings. The existing
`buildable_space` section owns buildable-land and usable-land policies together to
avoid keeping duplicate copies of the same setback, limit, or search values.
`create_default_fpg_core_config(buildable_space, *, candidate_circulation=None)`
constructs and validates built-in generation defaults,
plus quantity and ventilation defaults. Buildable-space policy and candidate
circulation routing policy remain supplied by the consumer; Core does not invent a
default circulation policy. Consumers can construct `FpgCoreConfig` directly to
provide custom feature configurations. Individual feature configs remain
constructible without this aggregate.

Quantity requests explicitly supply both `FloorPlanQuantitiesConfig` and
`WallAnalysisConfig`. Ventilation preparation explicitly receives both
`VentilationConfig` and `WallAnalysisConfig`; analysis of a prepared network
also receives `PressureSolverConfig` and `PhysicalMetricsConfig`. Prepared
networks remain reusable. Candidate circulation reports an unavailable required
route as a `NO_FEASIBLE_CIRCULATION` result. Invalid opening inputs raise
`OpeningInputError`; invalid solver models and extraction defects raise typed
execution errors. Post-processing works on a deep copy and returns the changed
floor plan in its result, leaving the supplied plan untouched.

Land stages also keep expected failures in their results. Buildable land reports
`NO_BUILDABLE_LAND` when valid setbacks leave no area; usable land reports
`NO_USABLE_LAND` when no rectangle satisfies the configured dimensions. Invalid
inputs and unexpected geometry failures remain typed exceptions.
