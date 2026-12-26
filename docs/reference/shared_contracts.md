# Shared contracts and exports

See the [consumer guide](../API_GUIDE.md) for integration and units.

### Package-wide aggregate configuration

`FpgCoreConfig` is an optional immutable aggregation boundary; individual operations
still receive only their feature config. `create_default_fpg_core_config` builds a
validated aggregate around the consumer's required `BuildableSpaceConfig`.
`decode_fpg_core_config(document, buildable_space=...)` compiles and validates an
edited generation document. `configuration_to_document` and
`decode_configuration_document(Model, document)` encode and decode supported typed
dataclass configuration values without persistence or profile selection:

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

`default_generation_document()` returns a newly loaded editable document on every
call. `compiled_generation_document(document=None)` compiles either the bundled
document or a fresh copy of the supplied document. Full and Average requirements are
available through `available_requirement_presets`, `requirement_document`, and
`requirement_preset`; `decode_requirement_document` validates consumer-authored
documents into the existing `PreprocessingRequest` contract.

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


### `fpg_core.domain` exports (62)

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
| `ExecutionMetadata` | dataclass/contract | `(include_details: 'bool', duration_seconds: 'float') -> None` | Small execution-wide metadata shared by feature operations. |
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
| `OpeningPurpose` | enum | `ROOM_CONNECTION='room_connection'; CASED_OPENING='cased_opening'; MAIN_ENTRANCE='main_entrance'; SECONDARY_ENTRANCE='secondary_entrance'; DAYLIGHT='daylight'` | Documented in the corresponding feature/shared section. |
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


