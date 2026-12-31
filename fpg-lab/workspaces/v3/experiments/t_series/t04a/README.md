# T-04-A: Independent Floor Plan Evaluation

This headless trial evaluates candidate JSON using separately supplied trusted
requirements and a trusted TOML policy. The candidate cannot provide criteria,
sizes, weights, tolerances, scores, buildable geometry, or derived facts.

Run `python -m fpg_lab run v3/t04a --help`. Pass candidate JSON as the first
argument; trusted requirements accept JSON or TOML and policy accepts TOML:

```text
python -m fpg_lab run v3/t04a candidate.json --requirements requirements.toml
python -m fpg_lab run v3/t04a candidate.json --requirements requirements.json --policy profile.toml --compact
```

Inputs use schema version 1, project units (10 units per metre), and the
coordinate frame documented in the V3 workspace README. Coordinates are finite
and on a 0.01 project-unit grid. A requirements document has `schema_version`,
`size` (`small`, `medium`, or `large`), `buildable`, and `rooms`. `buildable`
has a cardinal `front` plus either `rectangle` (`width`, `length`, optional
`origin`) or a `polygon` point array. Each requested room has an `id` and
`type`; `name`, per-room `size`, and trusted `attached_to` are optional. Optional
`max_occupied_area` and `required_openings` express additional trusted limits.

Candidate JSON has `schema_version`, `rooms`, and `openings`. Each room has an
`id`, `type`, and one polygon ring; an attached bathroom may include
`attached_to`. Each opening has an `id`, `kind` (`door`, `passage`, `window`),
`role` (`connection`, `main_entrance`, `secondary_entrance`, `daylight`,
`vehicle_access`), a two-point `segment`, and one or two room IDs in `rooms`.
The candidate cannot set the buildable boundary, room sizes, evaluation rules,
policy, tolerances, scores, or derived facts. Unknown fields and duplicate JSON
keys are rejected.

Results are machine-readable JSON. Architectural validity is `valid`, `invalid`,
or `undetermined`. Every mandatory rule has a stable result (`pass`, `fail`,
`not_applicable`, or `undetermined`). Findings include a stable code, subjects,
message and, in detailed output, measurements, units and evidence. A malformed
candidate, invalid trusted requirements, invalid policy, and a resource limit
produce distinct `input_error` kinds and process exit codes. The evaluator never
edits or repairs a candidate and does not produce a quality score in Phase 1.
This is not building-code certification.

Resource bounds are 2 MB per document, 256 rooms, 2,048 openings, 4,096
vertices per polygon, and coordinate magnitude 100,000,000 project units. A
rectangle witness search is capped at 150,000 candidate boxes; reaching that
limit returns `undetermined`. `DM-02` uses a fully contained axis-aligned square
whose side meets the room type's configured minimum usable dimension. This
allows L-shaped rooms with a qualifying primary region without treating their
bounding box as usable space. `DM-03` checks both garage rectangle orientations.

Circulation models a 6-unit square walking footprint by eroding room polygons
and connecting only validated, sufficiently wide doors and passages. Privacy
rules restrict the room graph during route search. `CI-05` checks hallway
regions against the configured clear width; this does not simulate furniture,
door swings, wall thickness, vehicle turning or building-code egress. The
geometry backend uses double-precision Shapely/GEOS predicates with policy
uncertainty bands; results near configured area or distance boundaries are
reported as undetermined where checked. Unsupported concave pocket shapes are
also undetermined rather than treated as passing.

`FP-02` measures single rectangular recess pockets against policy. Corner
offsets are not treated as recesses. Unsupported pocket decompositions return
`undetermined`; that uncertainty prevents an overall `valid` result. Quality
settings and weights are loaded and validated but no quality score is issued.

The policy file is an independent V3 copy of the planning draft. Changes to it
do not load or migrate V1/V2 configuration. The `requirements.default.toml` and
`requirements.average.toml` files are trusted starter presets.
