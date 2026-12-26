# Floor Plan Quantities

See the [consumer guide](../API_GUIDE.md) for execution envelopes and package
units. This feature derives physical wall geometry, area/wall/opening measurements,
and approximate tile and skirting quantities from a `FloorPlan`.

## Operation and input

`fpg_core.floor_plan_quantities.calculate_quantities(request, *, config,
wall_analysis_config, include_details=False)` accepts
`FloorPlanQuantityRequest(floor_plan: FloorPlan)` and returns
`FeatureExecution[FloorPlanQuantityResult, None]`. The result contains derived
physical geometry, architectural measurements, and material quantities. The
feature currently returns `details=None` whether or not detail collection is
enabled; metadata records the flag and elapsed time.

The calculation is a measurement estimate, not a procurement guarantee. It uses
the floor plan's geometry and openings, the quantity assumptions below, and the
shared wall analyzer. Invalid request types and geometry/measurement failures
raise `FloorPlanQuantityError`. Invalid quantity or wall-analysis configuration
types raise `FloorPlanQuantityConfigurationError`.

## Configuration

`FloorPlanQuantitiesConfig` defaults are also available as
`DEFAULT_QUANTITIES_CONFIG`. Horizontal lengths and tile dimensions use project
units (the default conversion is 10 project units per metre); vertical heights
are metres. Area and tile coverage results are square metres.

| Field | Default | Purpose and enforced constraints |
|---|---:|---|
| `wall_thickness` | 1.5 project units | Wall footprint width; finite in `[1, 3]`. |
| `wall_height` | 2.8 m | Vertical wall height; finite in `[2.4, 3.6]`. |
| `door_height` | 2.1 m | Door opening height; finite in `[1.9, 2.4]` and no greater than wall height. |
| `cased_opening_height` | 2.1 m | Cased opening height; finite in `[1.9, 2.4]` and no greater than wall height. |
| `window_height` | 1.2 m | General window height; finite in `[0.3, 1.8]`. |
| `window_sill_height` | 0.9 m | General sill height; at least 0.3 m. Sill plus window height must not exceed wall height. |
| `bathroom_window_height` | 0.6 m | Bathroom window height; finite in `[0.3, 0.9]`. |
| `bathroom_window_sill_height` | 1.5 m | Bathroom sill height; at least 0.6 m. Sill plus window height must not exceed wall height. |
| `general_floor_tiles` | `TileDimensions(6, 6)` | General tile width/length in project units, each in `[2, 12]`. |
| `bathroom_floor_tiles` | `TileDimensions(3, 3)` | Bathroom tile width/length in project units, each in `[1, 6]`. |
| `bathroom_wall_tiles` | `TileDimensions(3, 6)` | Bathroom wall tile width/length in project units, each in `[1, 12]`. |
| `bathroom_tiling_height` | 2.1 m | Height of tiled bathroom wall; finite in `[0.3, 3.6]` and no greater than wall height. |
| `general_floor_tile_wastage` | 0.10 | Fraction added to general floor coverage; `[0, 0.25]`. |
| `bathroom_floor_tile_wastage` | 0.10 | Fraction added to bathroom floor coverage; `[0, 0.25]`. |
| `bathroom_wall_tile_wastage` | 0.10 | Fraction added to bathroom wall coverage; `[0, 0.25]`. |
| `skirting_wastage` | 0.10 | Fraction added to eligible skirting length; `[0, 0.25]`. |

All numeric assumptions must be finite. `wall_analysis_config` is a separate
`geometry_analysis.WallAnalysisConfig`; its `coordinate_scale` must match the
floor plan's project-unit conversion and its positive tolerance controls wall
span matching. The wall analyzer's complete contract is in the
[Geometry Analysis reference](geometry_analysis.md#wall-analysis-configuration).

## Results

`FloorPlanQuantityResult` exposes `physical_geometry`, `measurements`, and
`materials`. Measurements include occupied and net room floor areas, interior
and exterior wall surfaces, paintable surfaces, and opening schedules. Material
quantities report minimum and purchase tile counts plus eligible skirting
lengths. Results include both raw measurement inputs and derived estimates so
consumers can present their assumptions.

## Usage example

```python
from fpg_core.floor_plan_quantities import (
    DEFAULT_QUANTITIES_CONFIG,
    FloorPlanQuantityRequest,
    calculate_quantities,
)
from fpg_core.geometry_analysis import WallAnalysisConfig

execution = calculate_quantities(
    FloorPlanQuantityRequest(example_floor_plan),
    config=DEFAULT_QUANTITIES_CONFIG,
    wall_analysis_config=WallAnalysisConfig(coordinate_scale=10),
)
quantity_result = execution.result
```

## Public exports

The feature root exports `calculate_quantities`, request/result and measurement
contracts, `FloorPlanQuantitiesConfig`, `TileDimensions`, and
`DEFAULT_QUANTITIES_CONFIG`. It does not own project persistence or purchasing
workflows.

### `fpg_core.floor_plan_quantities` exports (36)

| Export | Contract |
|---|---|
| `DEFAULT_QUANTITIES_CONFIG` | `FloorPlanQuantitiesConfig()` |
| `ArchitecturalMeasurements` | `floor_areas`, `interior_walls`, `exterior_walls`, `paintable_walls`, `openings`, `opening_counts` |
| `BathroomWallTileQuantity` | `gross_coverage_area_m2`, `opening_deduction_area_m2`, `net_coverage_area_m2`, `individual_tile_area_m2`, `required_coverage_area_m2`, `minimum_tile_count`, `purchase_tile_count`, `wastage_fraction`, `faces` |
| `FloorPlanQuantitiesConfig` | `wall_thickness`, `wall_height`, `door_height`, `cased_opening_height`, `window_height`, `window_sill_height`, `bathroom_window_height`, `bathroom_window_sill_height`, `general_floor_tiles`, `bathroom_floor_tiles`, `bathroom_wall_tiles`, `bathroom_tiling_height`, `general_floor_tile_wastage`, `bathroom_floor_tile_wastage`, `bathroom_wall_tile_wastage`, `skirting_wastage` |
| `FloorAreaMeasurements` | `original_occupied_area_m2`, `gross_building_footprint_m2`, `floor_level_wall_footprint_m2`, `total_net_usable_area_m2`, `rooms`, `by_room_type` |
| `FloorPlanQuantityRequest` | `floor_plan` |
| `FloorPlanQuantityResult` | `physical_geometry`, `measurements`, `materials` |
| `FloorPlanQuantityError` | Feature error for invalid geometry or measurement computation |
| `FloorPlanQuantityConfigurationError` | Feature error for invalid quantity or wall-analysis configuration |
| `MaterialQuantities` | `general_floor_tiles`, `bathroom_floor_tiles`, `bathroom_wall_tiles`, `skirting` |
| `OpeningCategory` | `MAIN_ENTRANCE_DOOR`, `SECONDARY_ENTRANCE_DOOR`, `INTERNAL_ROOM_DOOR`, `BATHROOM_DOOR`, `CASED_OPENING`, `GENERAL_WINDOW`, `BATHROOM_WINDOW` |
| `OpeningGeometry` | `opening`, `wall_id`, `face_ids`, `width`, `bottom`, `top` |
| `OpeningScheduleEntry` | `opening_id`, `opening_type`, `purpose`, `category`, `connected_room_ids`, `wall_id`, `face_ids`, `width_m`, `height_m`, `sill_height_m`, `area_m2` |
| `OpeningScheduleGroup` | `category`, `width_m`, `height_m`, `sill_height_m`, `count` |
| `PhysicalFloorPlanGeometry` | `walls`, `wall_faces`, `openings`, `wall_footprint`, `floor_level_wall_footprint`, `room_floor_geometry`, `building_footprint`, `wall_height`, `coordinate_scale` |
| `PaintableWallMeasurements` | `interior_net_area_m2`, `exterior_net_area_m2`, `rooms` |
| `RoomAreaMeasurement` | `room_id`, `room_type`, `net_area_m2` |
| `RoomPaintableWallMeasurement` | `room_id`, `room_type`, `net_area_m2` |
| `RoomTypeAreaMeasurement` | `room_type`, `net_area_m2` |
| `RoomTypeWallSurfaceMeasurement` | `room_type`, `gross_area_m2`, `opening_deduction_m2`, `net_area_m2` |
| `RoomWallSurfaceMeasurement` | `room_id`, `room_type`, `gross_area_m2`, `opening_deduction_m2`, `net_area_m2` |
| `TileDimensions` | `width`, `length` |
| `WallFace` | `id`, `wall_id`, `room_id`, `exposure`, `geometry` |
| `WallFaceLengthMeasurement` | `face_id`, `wall_id`, `room_id`, `eligible_length_m`, `opening_deduction_m`, `net_length_m` |
| `WallFaceMeasurement` | `face_id`, `wall_id`, `room_id`, `exposure`, `length_m`, `gross_area_m2`, `opening_deduction_m2`, `net_area_m2` |
| `WallGeometry` | `wall`, `footprint` |
| `WallLengthMeasurements` | `eligible_length_m`, `opening_deduction_m`, `net_length_m`, `faces` |
| `WallSurfaceMeasurements` | `gross_area_m2`, `opening_deduction_m2`, `net_area_m2`, `faces`, `by_room`, `by_room_type` |
| `SkirtingQuantity` | `gross_eligible_length_m`, `opening_deduction_m`, `net_required_length_m`, `purchase_length_m`, `wastage_fraction` |
| `TileQuantity` | `net_coverage_area_m2`, `individual_tile_area_m2`, `required_coverage_area_m2`, `minimum_tile_count`, `purchase_tile_count`, `wastage_fraction` |
| `calculate_quantities` | `request`, `config`, `wall_analysis_config`, `include_details` |
| `derive_physical_geometry` | `floor_plan`, `config`, `wall_analysis_config` |
| `measure_architecture` | `floor_plan`, `geometry`, `config` |
| `measure_interior_wall_lengths` | `geometry` |
| `measure_interior_wall_surfaces` | `geometry`, `bottom_height_m`, `top_height_m`, `room_types` |
| `measure_wall_surfaces` | `geometry`, `exposure`, `bottom_height_m`, `top_height_m`, `room_types` |
