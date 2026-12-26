# Configuration reference

This catalog is generated from the current public Core configuration dataclasses. It records constructor field types and constructor defaults; it does not replace the linked feature contract, which documents field purpose, units, enforced ranges, enum choices, cross-field rules, and effective profile defaults.

A field marked **Required** has no dataclass constructor default. A field marked **Factory** is created per instance. Feature-level built-in profiles may override constructor defaults and are linked below. Values and constraints not enforced by Core are not presented as guarantees.

Use [`default_generation_document()`](../API_GUIDE.md#generation-defaults) for an editable computational document, `decode_fpg_core_config()` for a validated aggregate (with consumer-supplied buildable-space policy), and the feature reference for independently constructed configurations. Full and Average requirements are documented in [requirement presets](requirements.md).

## Package aggregate

[Field behavior, units, and validation](shared_contracts.md#package-wide-aggregate-configuration)

### `BuildableSpaceConfig`

| Field | Type | Constructor default |
|---|---|---|
| `active_profile` | `SetbackProfile` | **Required** |
| `usable_land_constraints` | `UsableLandConstraints` | **Required** |
| `validation_limits` | `ValidationLimits` | **Required** |

### `FpgCoreConfig`

| Field | Type | Constructor default |
|---|---|---|
| `schema_version` | `int` | **Required** |
| `project_units_per_meter` | `int` | **Required** |
| `buildable_space` | `BuildableSpaceConfig` | **Required** |
| `preprocessing` | `PreprocessingConfig` | **Required** |
| `candidate_search` | `CandidateSearchConfig` | **Required** |
| `candidate_scoring` | `CandidateScoringConfig` | **Required** |
| `floor_plan_solver` | `ProfileCatalog` | **Required** |
| `post_processing` | `FloorPlanPostProcessingConfig` | **Required** |
| `openings` | `OpeningGenerationProfile` | **Required** |
| `floor_plan_scoring` | `FloorPlanScoringConfig` | **Required** |
| `candidate_circulation` | `CandidateCirculationConfig \| None` | None |
| `floor_plan_quantities` | `FloorPlanQuantitiesConfig` | FloorPlanQuantitiesConfig(...) |
| `ventilation` | `VentilationConfig` | VentilationConfig(...) |
| `ventilation_solver` | `PressureSolverConfig` | PressureSolverConfig(...) |
| `ventilation_metrics` | `PhysicalMetricsConfig` | PhysicalMetricsConfig(...) |
| `wall_analysis` | `WallAnalysisConfig` | WallAnalysisConfig(...) |

## Buildable Land

[Field behavior, units, and validation](buildable_land.md#configuration)

### `BuildableLandConfig`

| Field | Type | Constructor default |
|---|---|---|
| `setback_profile` | `SetbackProfile` | **Required** |
| `validation_limits` | `ValidationLimits` | **Required** |

## Usable Land

[Field behavior, units, and validation](usable_land.md#configuration)

### `UsableLandConfig`

| Field | Type | Constructor default |
|---|---|---|
| `minimum_width` | `int` | **Required** |
| `minimum_length` | `int` | **Required** |
| `search_resolution` | `int` | **Required** |
| `maximum_sweep_lines` | `int` | **Required** |

## Floor Plan Preprocessing

[Field behavior, units, and validation](floor_plan_preprocessing.md#configuration)

### `AspectRatioRule`

| Field | Type | Constructor default |
|---|---|---|
| `label` | `str` | **Required** |
| `canonical_value` | `float` | **Required** |

### `PreprocessingConfig`

| Field | Type | Constructor default |
|---|---|---|
| `room_count_rules` | `tuple[RoomCountRule, ...]` | **Required** |
| `supported_aspect_ratios` | `tuple[AspectRatioRule, ...]` | **Required** |
| `room_sizes` | `tuple[RoomSizeReference, ...]` | **Required** |
| `room_relations` | `tuple[RoomRelationReference, ...]` | **Required** |
| `mandatory_room_types` | `tuple[RoomType, ...]` | **Required** |
| `floor_area_buffer` | `float` | **Required** |
| `hallway_area_buffer` | `float` | **Required** |
| `max_hallway_room_count` | `int` | **Required** |
| `hallway_min_width` | `float` | **Required** |
| `candidate_search_grid_spacing` | `int` | **Required** |
| `default_room_size` | `str` | **Required** |
| `max_aspect_residual_units` | `float` | **Required** |
| `min_aspect_ratio` | `float` | 0.5 |
| `max_aspect_ratio` | `float` | 2.0 |
| `room_size_strategy` | `RoomSizeSelectionStrategy` | 'majority' |
| `size_normalization_exclusions` | `tuple[RoomType, ...]` | (<RoomType.HALLWAY: 'hallway'>,) |
| `excess_attached_bathrooms` | `ExcessAttachedBathroomPolicy` | 'reject' |
| `required_area_buffer` | `float \| None` | None |
| `hallway_max_width` | `float \| None` | None |
| `garage_minimum_length` | `float \| None` | None |

### `PreprocessingConfig`

| Field | Type | Constructor default |
|---|---|---|
| `room_count_rules` | `tuple[RoomCountRule, ...]` | **Required** |
| `supported_aspect_ratios` | `tuple[AspectRatioRule, ...]` | **Required** |
| `room_sizes` | `tuple[RoomSizeReference, ...]` | **Required** |
| `room_relations` | `tuple[RoomRelationReference, ...]` | **Required** |
| `mandatory_room_types` | `tuple[RoomType, ...]` | **Required** |
| `floor_area_buffer` | `float` | **Required** |
| `hallway_area_buffer` | `float` | **Required** |
| `max_hallway_room_count` | `int` | **Required** |
| `hallway_min_width` | `float` | **Required** |
| `candidate_search_grid_spacing` | `int` | **Required** |
| `default_room_size` | `str` | **Required** |
| `max_aspect_residual_units` | `float` | **Required** |
| `min_aspect_ratio` | `float` | 0.5 |
| `max_aspect_ratio` | `float` | 2.0 |
| `room_size_strategy` | `RoomSizeSelectionStrategy` | 'majority' |
| `size_normalization_exclusions` | `tuple[RoomType, ...]` | (<RoomType.HALLWAY: 'hallway'>,) |
| `excess_attached_bathrooms` | `ExcessAttachedBathroomPolicy` | 'reject' |
| `required_area_buffer` | `float \| None` | None |
| `hallway_max_width` | `float \| None` | None |
| `garage_minimum_length` | `float \| None` | None |

### `RoomCountRule`

| Field | Type | Constructor default |
|---|---|---|
| `room_type` | `RoomType` | **Required** |
| `minimum` | `int` | **Required** |
| `maximum` | `int` | **Required** |
| `client_selectable` | `bool` | True |

## Candidate Search

[Field behavior, units, and validation](candidate_search.md#configuration)

### `CandidateSearchConfig`

| Field | Type | Constructor default |
|---|---|---|
| `trial_count` | `int` | 500 |
| `max_grid_node_count` | `int` | 250000 |
| `random_seed` | `int \| None` | None |

## Candidate Circulation

[Field behavior, units, and validation](candidate_circulation.md#configuration)

### `CandidateCirculationConfig`

| Field | Type | Constructor default |
|---|---|---|
| `costs` | `RoutingCostProfile` | **Required** |
| `route_rules` | `tuple[CirculationRouteRule, ...]` | **Required** |
| `always_traversable_room_types` | `tuple[RoomType, ...]` | **Required** |
| `max_routing_passes` | `int` | 3 |
| `hallway_consolidation` | `HallwayConsolidationConfig` | Factory |

### `HallwayConsolidationConfig`

| Field | Type | Constructor default |
|---|---|---|
| `enabled` | `bool` | True |
| `minimum_separation_grid_steps` | `float` | 2.0 |
| `max_route_cost_increase_ratio` | `float` | 0.15 |

### `RoutingCostProfile`

| Field | Type | Constructor default |
|---|---|---|
| `empty_node_cost` | `float` | **Required** |
| `traversable_hint_node_cost` | `float` | **Required** |
| `turn_cost` | `float` | **Required** |
| `perimeter_bias_max_cost` | `float` | **Required** |
| `traffic_conflict_cost` | `float` | **Required** |

## Candidate Scoring

[Field behavior, units, and validation](candidate_scoring.md#configuration)

### `EvaluatorRule`

| Field | Type | Constructor default |
|---|---|---|
| `key` | `EvaluatorKey` | **Required** |
| `category` | `EvaluatorCategory` | **Required** |
| `enabled` | `bool` | True |
| `order` | `int` | 0 |
| `weight` | `float` | 1.0 |
| `minimum_score` | `float \| None` | None |
| `settings` | `Mapping[str, Any]` | Factory |

### `ExteriorClearanceRule`

| Field | Type | Constructor default |
|---|---|---|
| `room_types` | `tuple[RoomType, ...]` | **Required** |
| `required_clear_room_count` | `int` | **Required** |
| `clearance_width` | `float` | **Required** |
| `direction` | `LandSide` | **Required** |

### `ScoringConfig`

| Field | Type | Constructor default |
|---|---|---|
| `evaluator_rules` | `tuple[EvaluatorRule, ...]` | **Required** |
| `fail_fast_on_critical_failure` | `bool` | True |

### `ZoneSuitabilityConfig`

| Field | Type | Constructor default |
|---|---|---|
| `zone_count_per_axis` | `int` | 3 |
| `falloff_multiplier` | `float` | 1.5 |
| `valid_zones` | `Mapping[RoomType, tuple[tuple[int, int], ...]]` | Factory |

## Floor Plan Solver

[Field behavior, units, and validation](floor_plan_solver.md#configuration)

### `FloorPlanSolverConfig`

| Field | Type | Constructor default |
|---|---|---|
| `name` | `str` | **Required** |
| `hard_constraints` | `tuple[HardConstraintUse, ...]` | **Required** |
| `soft_constraints` | `tuple[SoftConstraintUse, ...]` | **Required** |
| `solver` | `SolverConfig` | Factory |
| `preparation` | `PreparationConfig` | Factory |
| `seed` | `SeedPolicy` | Factory |
| `hallway_count_range` | `tuple[int, int] \| None` | None |

### `PreparationConfig`

| Field | Type | Constructor default |
|---|---|---|
| `coordinate_scale` | `int` | 10 |
| `coordinate_step` | `int` | 1 |

### `SeedPolicy`

| Field | Type | Constructor default |
|---|---|---|
| `source` | `SeedSource` | 'none' |
| `require_source` | `bool` | False |
| `apply_hints` | `bool` | True |
| `position_tolerance` | `float \| None` | None |
| `size_tolerance` | `float \| None` | None |

### `SolverConfig`

| Field | Type | Constructor default |
|---|---|---|
| `max_time_seconds` | `float` | 30.0 |
| `num_search_workers` | `int` | 0 |
| `random_seed` | `int \| None` | None |
| `log_search_progress` | `bool` | False |
| `relative_gap_limit` | `float \| None` | None |
| `cp_model_presolve` | `bool` | True |

## Floor Plan Solver

[Field behavior, units, and validation](floor_plan_solver.md#built-in-profile-construction)

### `DefaultProfileSettings`

| Field | Type | Constructor default |
|---|---|---|
| `coordinate_scale` | `int` | 1 |
| `minimum_coverage_ratio` | `float` | 0.6 |
| `minimum_adjacency_overlap` | `float` | 10 |
| `attached_bathroom_minimum_shared_wall` | `float` | 10.0 |
| `initial_max_time_seconds` | `float` | 5.0 |
| `refinement_max_time_seconds` | `float` | 2.0 |
| `refinement_position_tolerance` | `float` | 10 |
| `refinement_size_tolerance` | `float` | 10 |
| `max_hallway_shared_wall` | `float` | 12.0 |
| `hallway_efficiency_weight` | `float` | 1.0 |
| `hallway_area_penalty_multiplier` | `int` | 1 |
| `hallway_preferred_max_length` | `float \| None` | 40.0 |
| `hallway_excess_length_penalty_multiplier` | `int` | 5 |

### `ProfileCatalog`

| Field | Type | Constructor default |
|---|---|---|
| `initial` | `GenerationProfile` | **Required** |
| `refinement_a` | `GenerationProfile` | **Required** |
| `refinement_b` | `GenerationProfile` | **Required** |

## Floor Plan Post-Processing

[Field behavior, units, and validation](floor_plan_post_processing.md#configuration)

### `ExteriorBoundaryRegularizationConfig`

| Field | Type | Constructor default |
|---|---|---|
| `maximum_front_offset` | `float` | 8.0 |
| `maximum_other_offset` | `float` | 5.0 |
| `general_max_shrinkage` | `float` | 3.0 |
| `general_max_expansion` | `float` | 5.0 |
| `hallway_max_shrinkage` | `float` | 0.0 |
| `hallway_max_expansion` | `float` | 3.0 |
| `veranda_max_shrinkage` | `float` | 5.0 |
| `veranda_max_expansion` | `float` | 15.0 |

### `ExteriorStepPolicy`

| Field | Type | Constructor default |
|---|---|---|
| `direction` | `str` | **Required** |
| `minimum_depth` | `float` | **Required** |
| `minimum_segment_length` | `float` | **Required** |
| `preferred_max_steps` | `int` | **Required** |

### `FloorPlanPostProcessingConfig`

| Field | Type | Constructor default |
|---|---|---|
| `name` | `str` | **Required** |
| `processors` | `tuple[ProcessorUse, ...]` | **Required** |
| `numeric` | `NumericPolicy` | Factory |
| `reject_existing_openings` | `bool` | True |

### `GridSnapConfig`

| Field | Type | Constructor default |
|---|---|---|
| `grid_size` | `float \| None` | None |

### `HallwayMergeConfig`

| Field | Type | Constructor default |
|---|---|---|
| `minimum_shared_wall` | `float` | 10.0 |

### `NumericPolicy`

| Field | Type | Constructor default |
|---|---|---|
| `tolerance` | `float` | 1e-06 |
| `grid_size` | `float` | 1.0 |

### `PlaceholderRemovalConfig`

| Field | Type | Constructor default |
|---|---|---|

### `RectilinearSimplificationConfig`

| Field | Type | Constructor default |
|---|---|---|

### `VerandaExpansionConfig`

| Field | Type | Constructor default |
|---|---|---|
| `enabled` | `bool` | True |
| `max_area_excess` | `float` | 0.05 |
| `max_width_excess` | `float` | 0.05 |
| `min_expansion_width` | `float` | 10.0 |

### `WallExtensionConfig`

| Field | Type | Constructor default |
|---|---|---|
| `rules` | `tuple[WallExtensionRule, ...]` | nested value; see feature reference |
| `exterior_steps` | `tuple[ExteriorStepPolicy, ...]` | nested value; see feature reference |
| `max_recess_ratio` | `float` | 0.0 |
| `max_recess_levels` | `int` | 1 |
| `min_pocket_area` | `float` | 1.0 |
| `min_contact_length` | `float` | 3.0 |
| `min_residual_edge` | `float` | 1.0 |
| `min_extension_width` | `float` | 3.0 |
| `min_extension_depth` | `float` | 1.0 |
| `hallway_min_extension_width` | `float` | 2.0 |
| `hallway_min_extension_depth` | `float` | 1.0 |
| `max_area_excess` | `float` | 0.05 |
| `max_width_excess` | `float` | 0.05 |
| `max_iterations` | `int` | 20 |
| `max_candidate_evaluations` | `int` | 4000 |
| `transformation_version` | `str` | 'wall_extension:v8' |
| `max_extensions_per_room` | `int` | 2 |
| `max_relative_area_growth` | `float` | 0.35 |
| `max_partial_depth_to_width` | `float` | 0.75 |
| `min_partial_wall_coverage` | `float` | 0.2 |
| `max_central_depth_fraction` | `float` | 0.15 |
| `hallway_max_widening_width` | `float` | 40.0 |
| `hallway_max_widening_depth` | `float` | 10.0 |
| `max_round_candidate_evaluations` | `int` | 1000 |
| `micro_repair_max_depth` | `float` | 2.0 |
| `micro_repair_max_relative_area` | `float` | 0.1 |
| `required_recess_ratio` | `float` | 1.0 |
| `repair_optional_recesses` | `bool` | False |

### `WallExtensionRule`

| Field | Type | Constructor default |
|---|---|---|
| `room_type` | `RoomType` | **Required** |
| `max_distance` | `float` | **Required** |
| `flexibility` | `float` | 0.5 |

## Floor Plan Openings

[Field behavior, units, and validation](floor_plan_openings.md#configuration)

### `DimensionConfig`

| Field | Type | Constructor default |
|---|---|---|
| `door_width` | `float` | 10.0 |
| `window_width` | `float` | 16.0 |
| `minimum_shared_wall` | `float` | 10.0 |

### `FeaturePolicy`

| Field | Type | Constructor default |
|---|---|---|
| `allowed_room_pairs` | `tuple[tuple[RoomType, RoomType], ...]` | nested value; see feature reference |
| `room_door_caps` | `tuple[tuple[RoomType, int], ...]` | nested value; see feature reference |
| `secondary_room_priority` | `tuple[RoomType, ...]` | (<RoomType.KITCHEN: 'kitchen'>, <RoomType.HALLWAY: 'hallway'>) |
| `window_room_types` | `tuple[RoomType, ...]` | nested value; see feature reference |
| `window_policies` | `tuple[tuple[RoomType, WindowPolicy], ...]` | Factory |
| `normal_connection_caps` | `tuple[tuple[RoomType, int], ...]` | nested value; see feature reference |
| `prevent_duplicate_connections` | `bool` | True |
| `main_side_priority` | `tuple[str, ...]` | ('south', 'east', 'north', 'west') |
| `secondary_side_priority` | `tuple[str, ...]` | ('north', 'west', 'east', 'south') |
| `window_side_priority` | `tuple[str, ...]` | ('east', 'north', 'south', 'west') |
| `required_access_room_types` | `tuple[RoomType, ...]` | nested value; see feature reference |
| `door_placement_priority` | `tuple[tuple[RoomType, int], ...]` | nested value; see feature reference |
| `strict_passage_caps` | `bool` | False |
| `group_windows_by_wall` | `bool` | False |
| `living_veranda_windows` | `bool` | False |
| `hallway_minimum_window_exposure` | `float` | 0.0 |
| `secondary_entrance_required` | `bool` | True |
| `main_entrance_room_types` | `tuple[RoomType, ...]` | () |
| `cased_opening_pairs` | `tuple[tuple[RoomType, RoomType], ...]` | () |
| `room_wall_passage_caps` | `tuple[tuple[RoomType, int], ...]` | () |
| `require_living_hallway_connectivity` | `bool` | False |
| `prefer_living_dining_cased_opening` | `bool` | False |
| `prefer_living_hallway_cased_opening_per_wall` | `bool` | False |
| `prefer_dining_hallway_cased_opening_per_wall` | `bool` | False |
| `prefer_hallway_access` | `bool` | False |

### `FloorPlanOpeningsConfig`

| Field | Type | Constructor default |
|---|---|---|
| `name` | `str` | **Required** |
| `enabled_features` | `tuple[str, ...]` | ('interior_doors', 'exterior_doors', 'windows') |
| `enabled_constraints` | `tuple[str, ...]` | ('shared_placement', 'room_door_limits', 'required_room_access') |
| `geometry` | `GeometryConfig` | Factory |
| `dimensions` | `DimensionConfig` | Factory |
| `policy` | `FeaturePolicy` | Factory |
| `objective` | `ObjectiveConfig` | Factory |
| `solver` | `SolverConfig` | Factory |
| `interior_doors` | `InteriorDoorConfig` | Factory |
| `main_entrance_policy` | `InteriorDoorPolicy \| None` | None |
| `secondary_entrance_policy` | `InteriorDoorPolicy \| None` | None |
| `cased_opening_policy` | `InteriorDoorPolicy \| None` | None |
| `cased_opening_width_range` | `tuple[float, float]` | (10.0, 25.0) |
| `secondary_entrance_prefer_rear_end` | `bool` | False |

### `GeometryConfig`

| Field | Type | Constructor default |
|---|---|---|
| `coordinate_scale` | `int` | 10 |
| `tolerance` | `float` | 1e-06 |
| `corner_clearance` | `float` | 5.0 |
| `window_spacing` | `float` | 5.0 |

### `InteriorDoorConfig`

| Field | Type | Constructor default |
|---|---|---|
| `default` | `InteriorDoorPolicy` | Factory |
| `overrides` | `tuple[tuple[RoomType, InteriorDoorPolicy], ...]` | Factory |

### `InteriorDoorPolicy`

| Field | Type | Constructor default |
|---|---|---|
| `door_width` | `float` | 10.0 |
| `preferred_clearance` | `float` | 5.0 |
| `minimum_clearance` | `float` | 0.0 |
| `minimum_shared_wall` | `float` | 10.0 |
| `placement_preference` | `Literal['wall_end', 'center', 'wall_span']` | 'wall_end' |
| `center_remaining_space_threshold` | `float \| None` | None |
| `desired_minimum_clearance` | `float \| None` | None |

### `ObjectiveConfig`

| Field | Type | Constructor default |
|---|---|---|
| `tier_order` | `tuple[str, ...]` | nested value; see feature reference |
| `strategy` | `Literal['legacy', 'coverage']` | 'legacy' |

### `SolverConfig`

| Field | Type | Constructor default |
|---|---|---|
| `max_time_seconds` | `float` | 10.0 |
| `num_search_workers` | `int` | 1 |
| `random_seed` | `int` | 0 |
| `cp_model_presolve` | `bool` | True |
| `log_search_progress` | `bool` | False |

### `WindowPolicy`

| Field | Type | Constructor default |
|---|---|---|
| `width` | `float` | 16.0 |
| `target_count` | `int` | 1 |
| `preferred_clearance` | `float` | 5.0 |
| `minimum_clearance` | `float` | 0.0 |
| `maximum_count` | `int \| None` | None |

## Floor Plan Scoring

[Field behavior, units, and validation](floor_plan_scoring.md#configuration)

### `EvaluatorRule`

| Field | Type | Constructor default |
|---|---|---|
| `key` | `EvaluatorKey` | **Required** |
| `group_key` | `GroupKey` | **Required** |
| `settings` | `object` | **Required** |
| `enabled` | `bool` | True |
| `order` | `int` | 0 |
| `weight` | `float` | 1.0 |
| `minimum_score` | `float \| None` | None |

### `FloorPlanScoringConfig`

| Field | Type | Constructor default |
|---|---|---|
| `groups` | `tuple[ScoringGroupRule, ...]` | **Required** |
| `evaluators` | `tuple[EvaluatorRule, ...]` | **Required** |
| `critical_gates_only` | `bool` | False |

### `FloorPlanScoringConfig`

| Field | Type | Constructor default |
|---|---|---|
| `groups` | `tuple[ScoringGroupRule, ...]` | **Required** |
| `evaluators` | `tuple[EvaluatorRule, ...]` | **Required** |
| `critical_gates_only` | `bool` | False |

### `ScoringGroupRule`

| Field | Type | Constructor default |
|---|---|---|
| `key` | `GroupKey` | **Required** |
| `enabled` | `bool` | True |
| `order` | `int` | 0 |
| `weight` | `float` | 1.0 |

## Floor Plan Quantities

[Field behavior, units, and validation](floor_plan_quantities.md#configuration)

### `FloorPlanQuantitiesConfig`

| Field | Type | Constructor default |
|---|---|---|
| `wall_thickness` | `float` | 1.5 |
| `wall_height` | `float` | 2.8 |
| `door_height` | `float` | 2.1 |
| `cased_opening_height` | `float` | 2.1 |
| `window_height` | `float` | 1.2 |
| `window_sill_height` | `float` | 0.9 |
| `bathroom_window_height` | `float` | 0.6 |
| `bathroom_window_sill_height` | `float` | 1.5 |
| `general_floor_tiles` | `TileDimensions` | Factory |
| `bathroom_floor_tiles` | `TileDimensions` | Factory |
| `bathroom_wall_tiles` | `TileDimensions` | Factory |
| `bathroom_tiling_height` | `float` | 2.1 |
| `general_floor_tile_wastage` | `float` | 0.1 |
| `bathroom_floor_tile_wastage` | `float` | 0.1 |
| `bathroom_wall_tile_wastage` | `float` | 0.1 |
| `skirting_wastage` | `float` | 0.1 |

## Floor Plan Ventilation

[Field behavior, units, and validation](floor_plan_ventilation.md#defaults-and-units)

### `PassageResistanceConfig`

| Field | Type | Constructor default |
|---|---|---|
| `coefficient` | `float` | 0.08 |
| `bend_coefficient` | `float` | 0.5 |

### `PhysicalMetricsConfig`

| Field | Type | Constructor default |
|---|---|---|
| `stagnant_airflow_tolerance_m3_s` | `float` | 1e-10 |
| `conservation_residual_tolerance_m3_s` | `float` | 0.0001 |

### `PressureSolverConfig`

| Field | Type | Constructor default |
|---|---|---|
| `max_iterations` | `int` | 100 |
| `absolute_airflow_tolerance_m3_s` | `float` | 1e-05 |
| `relative_airflow_tolerance` | `float` | 0.0001 |
| `pressure_regularization_pa` | `float` | 0.0001 |
| `minimum_damping` | `float` | 0.0009765625 |

### `VentilationConfig`

| Field | Type | Constructor default |
|---|---|---|
| `ceiling_height_m` | `float` | 2.8 |
| `standard_door_height_m` | `float` | 2.1 |
| `cased_opening_height_m` | `float` | 2.1 |
| `general_window_height_m` | `float` | 1.2 |
| `bathroom_window_height_m` | `float` | 0.6 |
| `open_garage_entrance_height_m` | `float` | 2.4 |
| `project_units_per_meter` | `int` | 10 |
| `max_straight_hallway_section_length_m` | `float \| None` | None |
| `reference_wind_speed_mps` | `float` | 2.0 |
| `air_density_kg_m3` | `float` | 1.2 |
| `wind_facing_pressure_coefficient` | `float` | 0.6 |
| `side_facing_pressure_coefficient` | `float` | -0.5 |
| `opposite_facing_pressure_coefficient` | `float` | -0.3 |
| `wind_direction_weights` | `tuple[tuple[WindDirection, float], ...]` | Factory |
| `availability` | `tuple[tuple[OpeningCategory, float, float], ...]` | Factory |
| `discharge_coefficients` | `tuple[tuple[OpeningCategory, float], ...]` | Factory |
| `passage_resistance` | `PassageResistanceConfig` | Factory |
| `scenario` | `VentilationScenario` | 'normal_use' |

## Geometry Analysis

[Field behavior, units, and validation](geometry_analysis.md#wall-analysis-configuration)

### `WallAnalysisConfig`

| Field | Type | Constructor default |
|---|---|---|
| `coordinate_scale` | `int` | 10 |
| `tolerance` | `float` | 1e-06 |

## Usage example

```python
from fpg_core import configuration_to_document, decode_configuration_document
from fpg_core.candidate_search import CandidateSearchConfig

document = configuration_to_document(CandidateSearchConfig(trial_count=80))
document["random_seed"] = 42
config = decode_configuration_document(CandidateSearchConfig, document)
```

## Effective default entry points

| Scope | Entry point | Consumer-owned inputs |
|---|---|---|
| Generation document | `default_generation_document()` | none; returns a fresh editable document |
| Compiled generation document | `compiled_generation_document(document=None)` | optional authored document; returns compiled derived values |
| Aggregate | `create_default_fpg_core_config(buildable_space, ...)` | required `BuildableSpaceConfig`; optional candidate circulation |
| Full / Average requirements | `requirement_document(name)` / `requirement_preset(name)` | preset name; document result is fresh and editable |
| Custom requirement | `decode_requirement_document(document, config=None)` | requirement document; optional preprocessing policy |

Feature roots expose individual default and profile constructors where available. See the linked feature contract for their effective values and validation rules.
