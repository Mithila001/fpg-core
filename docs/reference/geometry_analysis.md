# Geometry Analysis

This feature measures physical geometry without scoring policy, a generation specification, or post-processing. Scoring consumes it; post-processing uses it independently when selecting its own physical rooms, including solver placeholders. The caller retains room IDs and chooses the polygons included in each operation. No input floor plan is modified and there is no cache.

## Public API

Import the following from `fpg_core.geometry_analysis`:

- `WalkingNavigation(plan, clearance=3.0)` accepts a canonical `FloorPlan`, validates its rooms and openings, and builds a reusable clearance-aware visibility graph. `route(source_id, destination_id)` returns a `WalkingRoute` with room IDs, walking and direct distances, path coordinates, and an unreachable reason. Only two-room connection doors permit crossings; windows and walls block travel. Clearance is the radius of the walking footprint in project units. Invalid geometry or opening references raise `ValueError`. The visibility graph has quadratic edge cost and ignores furniture. For privacy-aware analysis, `route_with_penalties(source_id, destination_id, room_penalties)` minimizes cumulative room penalties (capped at 100) before walking distance, charging each distinct intermediate room once. `traversed_room_ids(route)` reports room interiors crossed by the centerline, excluding boundary-only contacts. Both methods reuse the same clearance-aware graph.
- `room_polygon(points)` constructs a Shapely `Polygon` from an iterable of `(x, y)` coordinates. For a canonical domain polygon use `((p.x, p.y) for p in room.boundary.points)`. Its `.area` and `.centroid` provide the room measurements.
- `occupied_footprint(polygons)` unions the supplied Shapely geometries.
- `shared_boundary(first, second)` returns the intersection of the two boundaries; its `.length` distinguishes wall contact from zero-length corner contact. It also measures contact between a region and a room. `boundary_distance(first, second)` measures the distance between their boundaries.
- `is_rectilinear(points, tolerance)` checks successive coordinate pairs, including the closing edge.
- `detect_voids(footprint)` returns a tuple of Shapely polygons for interior rings, with area available as `.area`; it applies no scoring threshold.
- `exterior_profile(footprint, direction)` measures the exact outward silhouette of a rectilinear footprint for `front` (negative y), `back` (positive y), `left` (negative x), or `right` (positive x). It returns an `ExteriorProfile` with `segments` and transitions in `steps`; empty intervals are not bridged. Segment coordinates are projected onto x for front/back and y for left/right. A step contains its location, depth, geometry and neighboring segments. The caller decides whether a step is undesirable.
- `directional_exposure(room, others, direction)` measures the room's outward-visible silhouette, subtracting projected obstructions even at a distance. `others` maps room ID strings to polygons and must exclude the room itself. Its `DirectionalExposure` reports total and longest continuous exposed lengths, exposed and obstructed line segments, blocking IDs, and full exposure. Continuous segments must occupy the same physical straight wall, even when separate walls project to adjacent intervals. The input polygons must be non-overlapping and rectilinear; the routine does not validate them.
- `measure_room_shape(polygon)` returns `RoomShapeMeasurements`: bounding width and height, boundary edge lengths, horizontal and vertical cross-section lengths at each vertex interval, and the concave-corner count. It assumes a simple rectilinear room polygon without holes. These are measurements, not suitability decisions.
- `detect_recesses(footprint, tolerance, *, include_section_entrances=False)` returns a tuple of `Recess` objects. It uses the existing orthogonal directional sweep, treating interior rings as voids. Set `include_section_entrances=True` to compute section entrances independently of scoring mode.
- `polygons(geometry)` and `lines(geometry)` recursively extract polygon and line components.

`Recess` exposes `polygon`, `entrance`, `direction`, `depth`, `sections`, and `branch_count`. `Section` exposes `polygon`, `width`, `depth`, `level`, `parents` (indices into the recess sections), `direction`, and `entrance` (possibly `None`). Region area and entrance width are available on the Shapely geometries. Results are mutable dataclasses and must be treated as caller-owned.

The API intentionally exposes Shapely geometries: inputs and outputs use the caller's consistent project units, lengths and tolerances use those units, and areas use square units. No unit conversion or validity repair is performed. Invalid inputs and Shapely operation failures propagate to the caller; do not interpret a failure as a zero measurement. The sweep is intended for rectilinear footprints.

## Wall analysis configuration

`analyze_wall_topology(floor_plan, config)` returns the shared
`PreparedFloorPlan` wall topology used by opening analysis and physical
quantities. Its `WallAnalysisConfig` fields are:

| Field | Default | Meaning and validation |
|---|---:|---|
| `coordinate_scale` | 10 | Integer grid units per project unit for wall matching; must be an integer at least 1. Use the same project-unit conversion as the floor plan's producer. |
| `tolerance` | `1e-6` | Positive finite project-unit tolerance used when matching wall spans and openings. |

`WallAnalysisError` is a `ValueError` subclass and signals that wall topology
could not be derived. The helper functions `matching_walls_for_opening` and
`opening_room_ids_match_wall` provide identity-aware checks against the prepared
topology; they do not apply opening-generation policy.

## Usage example

```python
from fpg_core.geometry_analysis import occupied_footprint, room_polygon, detect_voids

room = room_polygon(((0, 0), (10, 0), (10, 10), (0, 10)))
footprint = occupied_footprint([room])
voids = detect_voids(footprint)
```

## Public export inventory

### `fpg_core.geometry_analysis` exports (27)

| Export | Contract |
| --- | --- |
| `analyze_wall_topology` | `floor_plan`, `config` |
| `matching_walls_for_opening` | `opening`, `prepared`, `tolerance` |
| `opening_room_ids_match_wall` | `opening`, `wall` |
| `WallAnalysisConfig` | `coordinate_scale`, `tolerance` |
| `WallAnalysisError` | `ValueError` subclass for topology derivation failure |
| `WalkingNavigation` | `plan`, `clearance`; `route(source_id, destination_id)`; `route_with_penalties(source_id, destination_id, room_penalties)`; `traversed_room_ids(route)` |
| `WalkingRoute` | `source_id`, `destination_id`, `distance`, `direct_distance`, `points`, `reason` |
| `DirectionalExposure` | `exposed_length`, `longest_exposed_segment`, `exposed`, `obstructed`, `obstructing_room_ids`, `full_exposure` |
| `ExteriorProfile` | `direction`, `segments`, `steps` |
| `ExteriorWallSegment` | `start`, `end`, `position`, `geometry` |
| `ExteriorWallStep` | `location`, `depth`, `geometry`, `before`, `after` |
| `exterior_profile` | `footprint`, `direction` |
| `exterior_profiles` | `footprint`, `directions` |
| `Recess` | `polygon`, `entrance`, `direction`, `depth`, `sections`, `branch_count` |
| `RoomShapeMeasurements` | `width`, `height`, `edge_lengths`, `horizontal_widths`, `vertical_widths`, `concave_corners` |
| `Section` | `polygon`, `width`, `depth`, `level`, `parents`, `direction`, `entrance` |
| `boundary_distance` | `first`, `second` |
| `detect_recesses` | `footprint`, `tolerance`, `include_section_entrances` |
| `detect_voids` | `footprint` |
| `directional_exposure` | `room`, `others`, `direction` |
| `is_rectilinear` | `points`, `tolerance` |
| `lines` | `geometry` |
| `measure_room_shape` | `polygon` |
| `occupied_footprint` | `polygons` |
| `polygons` | `geometry` |
| `room_polygon` | `points` |
| `shared_boundary` | `first`, `second` |