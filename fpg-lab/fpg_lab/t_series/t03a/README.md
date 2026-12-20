# T03-A — hint map evaluation

T03-A evaluates the supplied room centers and hallway dimensions with approximate
circles and capsules. Its scores are research measurements of compatibility and
organization. They do not establish solver feasibility or measured correlation
with solver outcomes.

The local system configuration and template inputs started from the effective
M-A-1 research-default profile and saved presets at commit
`ce789d16c2781881523a376e94479d92a4e82089`, with T03-A-owned room-size references
in `system_configuration.json`. These references set each room type's minimum
width and area range by small, medium, or large house size; medium is the default
for the templates. Runtime preparation uses only the trial-owned files and
supported Core preprocessing. Experimental thresholds and weights are in
`configuration.json`. Lengths use ten project units per metre, and areas use one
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
and findings.

Run a reproducible headless candidate from the Lab directory:

```powershell
python -m fpg_lab.t_series.t03a --template Average --hallways 2 --seed 42
```

For a supplied arrangement, replace `--seed 42` with `--candidate path.json`.
The JSON is an object with `specification_id` and a `points` array. Obtain the
identity from `prepare(request, hallway_count).identity`. Each point has
`room_id`, `x`, and `y`. Verandas and
hallways additionally have an `orientation` of `horizontal` or `vertical`.
Hallways have an eligible integer `length`. IDs must match the prepared
specification. The command emits scores and diagnostics as JSON.

The geometry uses Shapely polygons with 16 segments per quadrant to approximate
circles and capsule ends. Distances between axes are analytic. Spatial
distribution samples the cluster envelope, capped at 80 samples per axis.
Connection corridors and graph paths indicate opportunities for placement and
openings, rather than actual walls or doors. The default living-front exposure
rule is applied only without a veranda. Minimum wall-length references are
capped at the available footprint projection.

The trial is removable by deleting its package and removing its catalogue entry.
It owns no shared database tables. Run its focused checks with
`python -m pytest fpg_lab/t_series/t03a/tests` from the Lab directory.
