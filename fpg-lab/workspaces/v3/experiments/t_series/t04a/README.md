# T-04-A: Independent Floor Plan Evaluation

Open **T-04-A · Independent Floor Plan Evaluation** from the FPG Lab dashboard.
The `/experiments/t04a` input view provides Full and Average trusted
requirements presets, editable requirements JSON, candidate JSON examples,
geometry preview and an explicit Evaluate action. Evaluation Results keeps the
submitted report tied to the candidate and requirements that produced it; edits
mark an earlier result stale. The interface does not create or repair plans.

The bundled examples are `valid_no_hallway`, `valid_l_shape`, and
`invalid_outside_boundary`. They load their matching `Example` requirements
document; the separate Full and Average TOML presets are also available. The L-shaped
veranda is passed to the evaluator as its submitted polygon, without
replacing it with a rectangle. The canvas displays the buildable boundary and
candidate room/opening geometry for inspection; rendering alone does not imply
validity.

This headless trial evaluates candidate JSON using separately supplied trusted
requirements and a trusted TOML policy. The candidate cannot provide criteria,
sizes, weights, tolerances, scores, buildable geometry, or derived facts.

Run `python -m fpg_lab run v3/t04a --help` for the headless entry point. Pass candidate JSON as the first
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
`undetermined`; that uncertainty prevents an overall `valid` result.

Phase 2 evaluates 27 architectural quality rules in eight domains. Quality
rules return raw scores on a 0–100 scale and their own measurements; the
central aggregator normalizes policy weights. Mandatory validity remains
independent. The official quality score is present only for a valid candidate
when all applicable, enabled, positively weighted rules have measurements.
Blocked measurements remain in weighted coverage and make the official score
unavailable. Disabled and zero-weight settings do not change validity.

`--compact` and the default detailed output are projections of the same
immutable evaluation result. Compact output includes validity, score status,
coverage, domain scores, fingerprints, mandatory violations and blocked
reasons, and actionable quality findings. Detailed output adds each quality
rule, raw measurements, findings, route evidence and configured/effective
weights. The public `project(result, detail)` function is available to Lab
consumers; it does not re-evaluate or change the result.

The geometric preferences are provisional. The current implementation reports
these evidence limits instead of guessing:

- SH-02 blocks concave-room branch quality until useful wings can be separated
  from inefficient appendages. A broad L shape is not scored as inherently bad.
- SH-04 blocks a room subject when its policy lacks a usable-core dimension;
  the veranda policy specifies depth but no breadth.
- FP-05 reuses FP-02's complete single-rectangular-pocket analysis. Unsupported
  pocket decomposition blocks the quality result.
- CI-06 and CI-08 use the validated, clearance-aware Phase 1 portal graph for
  permitted connectivity. Their path lengths are explicitly labeled approximate
  anchor proxies, not shortest-path proofs. CI-07 classifies simple rectangular,
  single-component hallway rooms by the number of connected functional room
  destinations (or an entrance plus a destination); other hallway geometry is
  blocked until branch geometry can be classified.
- OP-10 blocks duplicate openings on the same unordered room pair because the
  current input cannot establish whether they serve different functions or
  useful alternate routes. OP-12 labels a service-entry route length as
  approximate when the portal graph establishes reachability.

These scores need empirical review with varied conventional and unconventional
layouts before the provisional thresholds should be treated as calibrated
architectural guidance. None of the geometric opening or circulation measures
simulates daylight, ventilation, furniture, construction or code compliance.

The UI reads `configuration.default.toml` through the same trusted policy
loader used by the CLI and displays its profile ID and fingerprint. Adjust
quality domain weights in `[scoring.weights]` and rule weights in
`[scoring.rules.<rule-id>]`; the policy loader validates the complete file
before an evaluation can run. Candidate JSON is never used as policy input.

The policy file is an independent V3 copy of the planning draft. Changes to it
do not load or migrate V1/V2 configuration. The `requirements.default.toml` and
`requirements.average.toml` files are trusted starter presets.
