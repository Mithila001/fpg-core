# T-04-A: Independent Floor Plan Evaluation

Open **T-04-A · Independent Floor Plan Evaluation** from the FPG Lab dashboard.
The default `/experiments/t04a` page is the AI Experiment Manager. Prepare
trusted settings and copy a Codex MCP configuration there, then launch the
external agent in its own host. Recorded runs appear newest-first and open a
dedicated canvas-first monitor. Simulation is reserved for a later driver.
The small **Manual evaluator** link opens `/experiments/t04a/manual`, which
provides Full and Average trusted
requirements presets, editable requirements JSON, candidate JSON examples,
geometry preview and an explicit Evaluate action. Evaluation Results keeps the
submitted report tied to the candidate and requirements that produced it; edits
mark an earlier result stale. The tab retains the submitted candidate, requirements, resolved policy and result
as a snapshot for its current evaluation. The interface does not create or repair plans.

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

Results are machine-readable JSON. Evaluation proceeds through foundational,
critical and functional stages; the result schema is version 2. Architectural
validity is `valid`, `invalid`, or `undetermined`. Rules report `pass`, `fail`,
`measured`, `not_applicable`, `disabled`, `blocked`, `undetermined`, `error`,
or `skipped` according to the stage contract. Findings include a stable code,
subjects, message and, in detailed output, measurements, units and evidence. A malformed
candidate, invalid trusted requirements, invalid policy, and a resource limit
produce distinct `input_error` kinds and process exit codes. The evaluator never
edits or repairs a candidate.
This is not building-code certification.

Resource bounds are 2 MB per document, 256 rooms, 2,048 openings, 4,096
vertices per polygon, and coordinate magnitude 100,000,000 project units. A
rectangle witness search is capped at 150,000 candidate boxes; reaching that
limit returns `undetermined`. `DM-02` uses a fully contained axis-aligned square
whose side meets the room type's configured minimum usable dimension. This
allows L-shaped rooms with a qualifying primary region without treating their
bounding box as usable space. `DM-03` checks both garage rectangle orientations.

Circulation models a policy-configured square walking footprint by eroding room polygons
and connecting only validated, sufficiently wide doors and passages. Privacy
rules restrict the room graph during route search. `CI-05` checks opening-to-opening hallway clearance at the configured width; exact-width centre regions that collapse in the geometry backend remain undetermined; this does not simulate furniture,
door swings, wall thickness, vehicle turning or building-code egress. The
geometry backend uses double-precision Shapely/GEOS predicates with policy
uncertainty bands; results near configured area or distance boundaries are
reported as undetermined where checked. Unsupported concave pocket shapes are
also undetermined rather than treated as passing.

`FP-02` measures recess mouths and sections, including supported branches and perpendicular sections, against policy. Corner offsets are not treated as recesses. Unsupported pocket decompositions return `undetermined`; that uncertainty prevents an overall `valid` result.

The 30 registered functional rules report their own measurements and, where applicable, raw scores on a 0–100 scale; the
central aggregator normalizes policy weights. Functional
rules run only after foundational and critical acceptance. The official raw
quality score is present only when critical requirements pass and applicable,
enabled, positively weighted functional rules have complete measurements.
Blocked measurements remain in weighted coverage and make the official score
unavailable. Disabled and zero-weight settings do not change architectural
validity. `final_score` separately maps critical satisfaction and raw quality
onto a 0–100 architectural score, using `[evaluation].critical_score_ceiling`
(default 50). See the [V3 evaluation architecture](../../../docs/evaluation-architecture.md)
for the complete stage, status and scoring contract.

`--compact` and the default detailed output are projections of the same
immutable evaluation result. Compact output includes validity, score status,
coverage, domain scores, fingerprints, mandatory violations and blocked
reasons, and actionable quality findings. Detailed output adds each quality
rule, raw measurements, findings, route evidence and configured/effective
weights. The public `project(result, detail)` function is available to Lab
consumers; it does not re-evaluate or change the result.

The geometric preferences are provisional. The current implementation reports
these evidence limits instead of guessing:

- SH-02 uses a bounded largest-core and residual-wing heuristic. Broad wings are not penalized solely for concavity; complex decompositions may require further review.
- SH-04 uses configured usable dimensions. SI-01 accepts optional `[scoring.rules."SI-01".preferred_area_bands.<room_type>_<size>]` tables with positive `min` and `max` values; missing bands are not scored.
- FP-05 shares FP-02's section-level recess measurements; unsupported decompositions remain inconclusive.
- CI-06 and CI-08 use validated clearance-aware portal crossings and bounded visibility paths within the modeled clearance graph. CI-07 classifies single-component hallways and prunes unused branches when their bounded rectilinear cell graph is a tree; cyclic or oversized decompositions remain blocked.
- OP-10 and RE-01 are retired from active scoring. OP-12 measures entrance positioning; CI-09 measures service-entry route convenience.

These scores need empirical review with varied conventional and unconventional
layouts before the provisional thresholds should be treated as calibrated
architectural guidance. None of the geometric opening or circulation measures
simulates daylight, ventilation, furniture, construction or code compliance.

The UI reads `configuration.default.toml` through the same trusted policy
loader used by the CLI and displays its profile ID and fingerprint. Adjust
quality domain weights in `[scoring.weights]` and rule weights in
`[scoring.rules.<rule-id>]`; the policy loader validates the complete file
before an evaluation can run. Candidate JSON is never used as policy input.

The policy file is an independent V3 policy schema version 3. It requires a
critical score ceiling and positive weight for every registered critical rule.
Changes to it do not load or migrate V1/V2 configuration. The `requirements.default.toml` and
`requirements.average.toml` files are trusted starter presets.

The read-only AI experiment manager discovers records while it is open. The
monitor follows new evaluations unless a candidate is selected manually, and
keeps historical records available after an experiment ends. Its summary
includes evaluation progression and, when recorded, lifetime external MCP
interaction counts and payload totals. External handler calls are distinct from
internal runtime activity events. Historical records without interaction
telemetry show it as unavailable. See the [MCP observability contract](../../../docs/mcp-experiments.md#experiment-observability).

The monitor's displayed active duration is a local estimate between persisted
updates; terminal records show their frozen duration. Graceful shutdown records
an outcome for admitted pending evaluations. A hard process termination can
leave the last durable record pending because no final evaluation result can be
safely inferred.

The monitor labels raw functional quality and combined final scores separately.
Its configured target is a raw functional score threshold; target achievement
does not establish architectural acceptance. The best candidate is the accepted
candidate with the highest combined final score. Older records without stored
acceptance or final-score fields remain unknown for those measures.

