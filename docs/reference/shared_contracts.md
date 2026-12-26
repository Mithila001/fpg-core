# Shared contracts and exports

See the [consumer guide](../API_GUIDE.md) for integration and units.

### Package-wide aggregate configuration

`FpgCoreConfig` is an optional immutable aggregation boundary; individual operations
still receive only their feature config. `create_default_fpg_core_config` builds a
validated aggregate around the consumer's required `BuildableSpaceConfig`.
`default_generation_document()` is the authored generation-stage document;
`compiled_generation_document()` resolves its derived sizing and cross-stage
values. `decode_fpg_core_config(document, buildable_space=...)` compiles and
validates an edited authored document.

`default_fpg_core_config_document(buildable_space, ...)` instead returns a fresh,
complete snapshot of the effective aggregate, including all typed feature
sections. It includes consumer-owned buildable-space policy and records
`candidate_circulation` as `null` unless supplied. Serialize the snapshot with
`configuration_to_document(config)` and restore it with
`decode_fpg_core_config_snapshot(document)`. `decode_fpg_core_config` also accepts
this snapshot form, identified by `schema_version`; it does not compile snapshot
values a second time. `decode_configuration_document(FpgCoreConfig, document)`
uses the same snapshot decoder. Feature settings with registry-owned types use
their feature decoders. These APIs do not persist or select profiles:

```python
FpgCoreConfig(
    schema_version: int,
    project_units_per_meter: int,
    buildable_space: BuildableSpaceConfig,
    preprocessing: PreprocessingConfig,
    candidate_search: CandidateSearchConfig,
    candidate_scoring: candidate_scoring.ScoringConfig,
    floor_plan_solver: floor_plan_solver.ProfileCatalog,
    post_processing: floor_plan_post_processing.FloorPlanPostProcessingConfig,
    openings: floor_plan_openings.OpeningGenerationProfile,
    floor_plan_scoring: floor_plan_scoring.FloorPlanScoringConfig,
    candidate_circulation: candidate_circulation.CandidateCirculationConfig | None = None,
    floor_plan_quantities: FloorPlanQuantitiesConfig = ...,
    ventilation: VentilationConfig = ...,
    ventilation_solver: PressureSolverConfig = ...,
    ventilation_metrics: PhysicalMetricsConfig = ...,
    wall_analysis: WallAnalysisConfig = ...,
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

`default_generation_document()` returns a newly loaded editable document on every
call. `compiled_generation_document(document=None)` compiles either the bundled
document or a fresh copy of the supplied document. Full and Average requirements are
available through `available_requirement_presets`, `requirement_document`, and
`requirement_preset`; `decode_requirement_document` validates consumer-authored
documents into the existing `PreprocessingRequest` contract.

### `fpg_core` exports (30)

| Export | Contract |
|---|---|
| `BuildableSpaceConfig` | `active_profile`, `usable_land_constraints`, `validation_limits` |
| `FpgCoreConfigError` | Aggregate configuration validation error |
| `FpgCoreConfig` | `schema_version`, `project_units_per_meter`, `buildable_space`, `preprocessing`, `candidate_search`, `candidate_scoring`, `floor_plan_solver`, `post_processing`, `openings`, `floor_plan_scoring`, `candidate_circulation`, `floor_plan_quantities`, `ventilation`, `ventilation_solver`, `ventilation_metrics`, `wall_analysis` |
| `create_default_fpg_core_config` | `buildable_space`, `candidate_circulation` |
| `validate_fpg_core_config` | `config` |
| `configuration_to_document` | `value` |
| `decode_configuration_document` | `model`, `document` |
| `decode_fpg_core_config` | `document`, optional `buildable_space`; snapshots carry their own policy |
| `decode_fpg_core_config_snapshot` | `document` |
| `default_fpg_core_config_document` | `buildable_space`, `candidate_circulation` |
| `compiled_generation_document` | `document` |
| `default_generation_document` | no arguments |
| `available_requirement_presets` | no arguments |
| `decode_requirement_document` | `document`, `config` |
| `requirement_document` | `name` |
| `requirement_preset` | `name`, `config` |

## Shared Domain Contract Reference

All contracts in this section are public from `fpg_core.domain`. `RoomId`,
`OpeningId`, `EvaluatorKey`, and `GroupKey`-style identifiers are string-based typed
aliases; construct them from non-empty strings where the owning feature requires it.

### Execution contracts

```python
ExecutionMetadata(include_details: bool, duration_seconds: float)
FeatureExecution[TResult, TDetails](
    result: TResult,
    details: TDetails | None,
    metadata: ExecutionMetadata,
)
```

Duration is finite, non-negative, and measured in seconds. Except for Candidate
Scoring's documented direct result, feature operations return this envelope.
`include_details` controls optional detail collection without changing result types.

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
Opening types are `door` (traversable opening family) and `window`; purposes are
`room_connection`, `cased_opening`, `main_entrance`, `secondary_entrance`,
and `daylight`. A cased opening has no door leaf and participates in traversal
like a room connection. Consumers rendering physical doors must distinguish
its purpose. Geometry-changing post-processing
mutates the supplied `FloorPlan`; opening generation and both scoring features do not.

## Shared Public Export Inventory
| `__version__` | Public export; see its feature contract above. |
| `CandidateCirculationConfig` | Public export; see its feature contract above. |
| `CandidateSearchConfig` | Public export; see its feature contract above. |
| `FloorPlanQuantitiesConfig` | Public export; see its feature contract above. |
| `PhysicalMetricsConfig` | Public export; see its feature contract above. |
| `PressureSolverConfig` | Public export; see its feature contract above. |
| `PreprocessingConfig` | Public export; see its feature contract above. |
| `VentilationConfig` | Public export; see its feature contract above. |
| `WallAnalysisConfig` | Public export; see its feature contract above. |
| `CoreError` | Public export; see its feature contract above. |
| `ExecutionError` | Public export; see its feature contract above. |
| `InvalidConfigurationError` | Public export; see its feature contract above. |
| `InvalidInputError` | Public export; see its feature contract above. |
| `canonical_aspect_ratio` | Public export; see its feature contract above. |

### `fpg_core` exports (8)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `__version__` | constant/type alias | `'0.3.0'` | Documented in the corresponding feature/shared section. |
| `BuildableSpaceConfig` | dataclass/contract | `(active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') -> None` | BuildableSpaceConfig(active_profile: 'SetbackProfile', usable_land_constraints: 'UsableLandConstraints', validation_limits: 'ValidationLimits') |
| `CandidateSearchConfig` | dataclass/contract | `(trial_count: 'int' = 500, max_grid_node_count: 'int' = 250000, random_seed: 'int \| None' = None) -> None` | Reusable controls for how Candidate Search performs a search. |
| `FpgCoreConfig` | dataclass/contract | `(schema_version: 'int', project_units_per_meter: 'int', buildable_space: 'BuildableSpaceConfig', preprocessing: 'PreprocessingConfig', candidate_search: 'CandidateSearchConfig', candidate_scoring: 'CandidateScoringConfig', floor_plan_solver: 'ProfileCatalog', post_processing: 'PostProcessingProfile', openings: 'OpeningGenerationProfile', floor_plan_scoring: 'FloorPlanScoringConfig') -> None` | FpgCoreConfig(schema_version: 'int', project_units_per_meter: 'int', buildable_space: 'BuildableSpaceConfig', preprocessing: 'PreprocessingConfig', candidate_search: 'CandidateSearchConfig', candidate_scoring: 'CandidateScoringConfig', floor_plan_solver: 'ProfileCatalog', post_processing: 'PostProcessingProfile', openings: 'OpeningGenerationProfile', floor_plan_scoring: 'FloorPlanScoringConfig') |
| `FpgCoreConfigError` | exception | `constructor has no separately inspectable signature` | Documented in the corresponding feature/shared section. |
| `PreprocessingConfig` | dataclass/contract | `(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) -> None` | PreprocessingConfig(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) |
| `validate_fpg_core_config` | function | `validate_fpg_core_config(config: 'FpgCoreConfig') -> 'None'` | Documented in the corresponding feature/shared section. |
| `canonical_aspect_ratio` | function | `canonical_aspect_ratio(value: 'float', rules: 'tuple[AspectRatioRule, ...]', *, tolerance: 'float' = 1e-06) -> 'float \| None'` | Documented in the corresponding feature/shared section. |


### `fpg_core.domain` exports (69)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `BuildableLand` | `boundary`, `area`, `edge_setbacks` |
| `BuildableSpaceErrorCode` | `INVALID_REQUEST`, `INVALID_LAND_BOUNDARY`, `NON_CONVEX_LAND`, `SELF_INTERSECTING_LAND`, `INVALID_ROAD_ATTACHMENT`, `MULTIPLE_MAIN_ENTRY_ROADS`, `UNSUPPORTED_ROAD_TYPE`, `REFERENCE_DATA_ERROR`, `SETBACK_ELIMINATES_BUILDABLE_LAND`, `BUILDABLE_LAND_CALCULATION_FAILED`, `NO_USABLE_LAND_FOUND`, `SEARCH_LIMIT_EXCEEDED`, `USABLE_LAND_CALCULATION_FAILED`, `UNEXPECTED_BUILDABLE_SPACE_ERROR` |
| `BuildableSpaceReferenceData` | `schema_version`, `project_units_per_meter`, `active_profile`, `usable_land_constraints`, `validation_limits` |
| `BuildableSpaceRequestData` | `land_boundary`, `roads` |
| `BuildableSpaceResult` | `original_land_area`, `buildable_land`, `usable_land`, `reference_profile`, `project_units_per_meter` |
| `BuildableSpaceStage` | `REQUEST_VALIDATION`, `REFERENCE_DATA`, `BUILDABLE_LAND`, `USABLE_LAND`, `RESPONSE` |
| `CandidateMap` | `grid`, `points` |
| `CandidatePoint` | `room_id`, `x`, `y`, `room_type`, `hint_index` |
| `CandidateSearchSpace` | `origin_x`, `origin_y`, `width`, `length`, `grid_spacing` |
| `CirculationGrid` | `width`, `length`, `scale`, `origin_x`, `origin_y` |
| `CirculationGridNode` | `x_index`, `y_index`, `x`, `y` |
| `CirculationRouteRule` | `id`, `name`, `source_room_type`, `destination_room_type`, `destination_selection`, `traffic_class`, `allowed_transit_room_types`, `importance_weight`, `required_transit_room_types`, `allow_global_transit`, `distance_policy` |
| `CirculationTrafficClass` | `PUBLIC`, `PRIVATE` |
| `ConstraintStrength` | `HARD`, `SOFT` |
| `DestinationSelection` | `ALL_MATCHING`, `LOWEST_COST_MATCH`, `ASSIGNED_RELATION` |
| `RouteDistancePolicy` | `preferred_max_grid_steps`, `over_limit_score_multiplier` |
| `EdgeClassification` | `edge_index`, `side` |
| `EdgeSetback` | `edge_index`, `side`, `base_setback`, `road_adjustment`, `final_setback`, `road_type` |
| `ExecutionMetadata` | `include_details`, `duration_seconds` |
| `FeatureExecution` | `result`, `details`, `metadata` |
| `FloorPlan` | `boundary`, `rooms`, `openings`, `identity_redirects`, `applied_transformations` |
| `FloorPlanGenerationSpec` | `floor`, `rooms`, `room_relations` |
| `FloorPlanOpening` | `id`, `opening_type`, `purpose`, `start`, `end`, `connected_room_ids` |
| `FloorPlanRoom` | `id`, `room_type`, `name`, `boundary`, `role`, `parent_room_id`, `metadata` |
| `FloorSpec` | `width`, `length` |
| `FloorWidthAlignment` | `PARALLEL_TO_ENTRY_ROAD`, `PERPENDICULAR_TO_ENTRY_ROAD` |
| `GridRoutingCostProfile` | `empty_node_cost`, `traversable_hint_node_cost`, `turn_cost`, `perimeter_bias_max_cost` |
| `FinalCirculation` | `routes`, `hallways` |
| `CirculationPathDetails` | `rule_id`, `rule_name`, `traffic_class`, `destination_selection`, `allowed_transit_room_types`, `required_transit_room_types`, `required_transit_point_keys`, `importance_weight`, `source_point_key`, `source_room_id`, `source_room_type`, `destination_point_key`, `destination_room_id`, `destination_room_type`, `nodes`, `step_count`, `manhattan_step_count`, `detour_step_count`, `turn_count`, `manhattan_reference_cost`, `costs`, `path_efficiency_score`, `distance_policy` |
| `RetainedHallwayTraffic` | `point_key`, `room_id`, `hint_index`, `x`, `y`, `public_route_count`, `private_route_count`, `public_importance_weight`, `private_importance_weight`, `traffic_class` |
| `HallwayClassification` | `room_id`, `hint_index`, `traffic_class` |
| `HallwayRoomCountRange` | `maximum`, `minimum` |
| `HallwayTrafficClass` | `PUBLIC`, `PRIVATE`, `MIXED`, `UNCLASSIFIED`, `UNUSED` |
| `LandEdge` | `index`, `source_edge_index`, `segment` |
| `LandSide` | `FRONT`, `BACK`, `LEFT`, `RIGHT` |
| `MatchPolicy` | `AND`, `OR` |
| `NormalizedLand` | `boundary`, `edges`, `main_entry_road` |
| `OpeningId` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `OpeningPurpose` | `ROOM_CONNECTION`, `CASED_OPENING`, `MAIN_ENTRANCE`, `SECONDARY_ENTRANCE`, `DAYLIGHT` |
| `OpeningType` | `DOOR`, `WINDOW` |
| `Point` | `x`, `y` |
| `Polygon` | `points` |
| `RoadAttachment` | `boundary_edge_index`, `role`, `road_type` |
| `RoadRole` | `MAIN_ENTRY` |
| `ResolvedCandidateGrid` | `x_positions`, `y_positions` |
| `RoadType` | `MAIN_ROAD`, `PRIVATE_ROAD` |
| `RoomId` | constant/type alias | `NewType instance` | NewType creates simple unique types with almost zero runtime overhead. |
| `RoomMetadata` | `source_room_ids`, `applied_transformations` |
| `RoomRelationSpec` | `source_room_id`, `target_room_ids`, `match_policy`, `strength` |
| `RoomRole` | `STANDARD`, `SOLVER_PLACEHOLDER` |
| `RoomSizeSpec` | `min_width`, `max_width`, `min_area`, `max_area`, `width_axis` |
| `RoomSpec` | `id`, `room_type`, `name`, `size` |
| `RoomType` | `BEDROOM`, `BATHROOM`, `ATTACHED_BATHROOM`, `LIVING_ROOM`, `KITCHEN`, `DINING_ROOM`, `HALLWAY`, `VERANDA`, `GARAGE` |
| `RoomWidthAxis` | `ANY`, `X`, `Y` |
| `RouteCostBreakdown` | `movement_cost`, `perimeter_bias_cost`, `turn_cost`, `traffic_conflict_cost`, `total_cost` |
| `Segment` | `start`, `end` |
| `SetbackCalculationMode` | `BASE_PLUS_ROAD_ADJUSTMENT` |
| `SetbackProfile` | `name`, `status`, `description`, `calculation_mode`, `base_setbacks`, `road_adjustments` |
| `UsableLand` | `boundary`, `width`, `length`, `area`, `floor_width_alignment`, `entry_road_edge_index` |
| `UsableLandConstraints` | `minimum_width`, `minimum_length`, `search_resolution`, `maximum_sweep_lines` |
| `ValidationLimits` | `minimum_vertex_count`, `maximum_vertex_count`, `maximum_absolute_coordinate` |
| `AnalyzedWall` | `id`, `orientation`, `fixed_coordinate`, `start`, `end`, `kind`, `room_ids`, `exterior_side` |
| `PreparedFloorPlan` | `walls`, `rooms_by_id`, `scale` |
| `WallKind` | `EXTERIOR`, `SHARED` |
| `WallOrientation` | `HORIZONTAL`, `VERTICAL` |
| `WallSide` | `SOUTH`, `EAST`, `NORTH`, `WEST` |
| `DEFAULT_ROOM_SIZE_MAX_RATIO` | Public export; see its feature contract above. |
| `DEFAULT_ROOM_SIZE_PAIRS` | Public export; see its feature contract above. |
| `DEFAULT_ROOM_SIZE_SPREADS` | Public export; see its feature contract above. |
