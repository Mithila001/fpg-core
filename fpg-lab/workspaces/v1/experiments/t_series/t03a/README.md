# T03-A — hint map evaluation

Uses the [Workspace V1 Core snapshot](../../../README.md).

T03-A evaluates the supplied room centers and hallway dimensions with approximate
circles and capsules. Its scores are research measurements of compatibility and
organization. They do not establish solver feasibility or measured correlation
with solver outcomes.

The local system configuration and template inputs started from the effective
M-A-1 research-default profile and saved presets at commit
`ce789d16c2781881523a376e94479d92a4e82089`, with T03-A-owned room-size references
in `system_configuration.toml`. These references set each room type's minimum
and maximum widths and areas for small, medium, and large house sizes. Runtime
preparation uses MA2's lower-level preprocessing with the trial-owned settings.
The trial's configured hallway count range must fit MA2's supported range of
1–10. Experimental thresholds and weights are in
`configuration.toml`. Lengths use ten project units per metre, and areas use one
hundred square units per square metre.

Open T-03-A from the Lab experiment list. Prepare a template and inventory,
arrange footprints, and evaluate. The canvas shows a 10-unit grid; drag empty space
to pan, or drag a footprint to move it. Clicking a footprint also selects its room
in the controls. Room position, orientation and eligible hallway length changes
update the canvas automatically. Use the mouse wheel to zoom around the pointer. Room movement does
not change the zoom level. The arrangement and latest result belong to the current
browser tab. Changing preparation inputs automatically prepares a new
arrangement and resets placement; the canvas displays the actual prepared floor,
which can be smaller than the requested maximum dimensions. The result view reports the critical and functional contributions
and findings. Its clearance, occupancy and distribution, adjacency, and
circulation and traffic views display the evaluated footprints. Drag to pan
and use the mouse wheel to zoom. Adjacency lines connect room centers for
relationships with findings. Circulation lines connect room centers along
reachable room sequences and are schematic rather than exact routed geometry.
Use **Generation comparison** on that view to run MA2 headlessly.

Save a named setup from the configuration sidebar to retain its room inventory
and arrangement in `config/local/v1/t03a/setups.toml`. Selecting a setup loads it, and the
selected name and current draft remain available in the browser tab. Save
updates the chosen name, and Delete removes it. If system settings
change, the arrangement is prepared again before use.
Select baseline, zoning, hints, or both, and choose independent run counts.
The comparison workspace shows aggregate tables and charts in its Summary tab.
The Floor plans tab lets you select a run and inspect its plan and details.
The modes share the prepared specification and corresponding runs use matching
seeds. The comparison stores its configuration, summary and individual outcomes
under `data/v1/t_series/t03a/runs/`. The initial time budget covers the initial
solver stage. Cancellation retains completed runs
and takes effect at MA2's stage boundaries.
Comparisons continue when the page is reloaded while the Lab process remains
running. Reopening the comparison restores its settings and completed runs.
Saved comparisons remain available after a Lab restart. The running job and
its cancellation controls live in the current Lab process.
It uses the evaluated room centers and the same prepared floor, room limits,
identities and hallway count. Circles, capsules and discrete hallway lengths
are used by the hint map evaluation. The solver receives center hints and uses
the trial's solver and opening settings, including its own coverage target.
The result view shows the plan when one is available, the solver outcome and
the elapsed generation time. Editing the configuration or arrangement requires
a new evaluation before generation.

Run a reproducible headless candidate from the Lab directory:

```powershell
python -m fpg_lab run v1/t03a --template Average --hallways 2 --seed 42
```

For a supplied arrangement, replace `--seed 42` with `--candidate path.json`.
The JSON is an object with `specification_id` and a `points` array. Obtain the
identity from `prepare(request, hallway_count).identity`. Each point has
`room_id`, `x`, and `y`. Verandas and
hallways additionally have an `orientation` of `horizontal` or `vertical`.
Hallways have an eligible integer `length`. IDs must match the prepared
specification. The command emits scores, diagnostics and the saved run ID
as JSON. Open saved evaluations from the T03A start page.

The geometry uses Shapely polygons with 16 segments per quadrant to approximate
circles and capsule ends. Distances between axes are analytic. Spatial
distribution samples the cluster envelope, capped at 80 samples per axis.
Connection corridors and graph paths indicate opportunities for placement and
openings, rather than actual walls or doors. The default living-front exposure
rule is applied only without a veranda. Minimum wall-length references are
capped at the available footprint projection.

The catalogue discovers this trial from its package. Run focused checks with
`python -m fpg_lab workspace v1 test workspaces/v1/experiments/t_series/t03a/tests` from the Lab directory.
