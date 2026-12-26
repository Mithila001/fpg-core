# Floor-plan post-processing

`post_process_floor_plan(PostProcessingRequest(floor_plan=..., config=..., specification=...), include_details=...)` runs a configured sequence of geometry processors. Unlike several other features, the supplied `FloorPlan` is the **working mutable object**.

## Pipeline and defaults

`INITIAL_GENERATION_PROFILE` runs processors in this order:

1. `remove_placeholder_rooms` (required, validate after)
2. `grid_snap` (required, validate after)
3. `veranda_expansion`
3. `wall_extension`
4. `hallway_merge`
5. `rectilinear_simplification`

The order matters; do not reorder processors based only on names. Each `ProcessorUse` specifies its typed config, `required` status, and `validate_after`. The profile also owns numeric tolerance/grid policy and whether existing openings are rejected. Geometry-changing profiles normally reject input plans with openings, so use post-processing **before** opening generation.

Wall extension classifies required and optional footprint regions, prioritizes full
original-wall availability and calculated room flexibility, and constructs bounded
directional rectangles in a greedy transaction. It accepts only valid local repairs
under its own geometric and room-size policies. Original room specifications are required for
repair, but solver configuration and solver constraints are not inherited. See the [consumer contract](../reference/floor_plan_post_processing.md).

## Mutation, rollback, and identity

- Successful processors can mutate the source plan. The pipeline snapshots before each processor, restoring on failure.
- Required failure stops the pipeline; optional failure may let later processors continue. The result contains a structured `PipelineStatus`, floor plan, and optional failure.
- `DEBUG` captures per-processor execution, timing, affected room IDs, identity redirects, failure, and rollback. Preserve identity redirects when merging hallways and removing placeholders.
- `PostProcessingProfile` is a compatibility alias for `FloorPlanPostProcessingConfig`; prefer `config=` on requests.

Custom `FloorPlanProcessor` implementations register through `ProcessorRegistry` and declare IDs, typed config, and prerequisites. Keep validators and rollback behavior aligned with every geometry-changing processor.

Sources: `floor_plan_post_processing/profiles.py`, `pipeline.py`, `processors/`, `registry.py`, `validation.py`.
