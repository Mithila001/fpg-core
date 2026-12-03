# T01A — Quality-Diversity Candidate Search implementation plan

Status: approved concept and proposed engineering defaults; implementation pending.
Target: `feature-b`. Complete Phase 1 in order, then perform Phase 2 once.
This is a research implementation, not a production Core replacement.

## Outcome and boundaries

Provide a runnable T01A experiment in FPG Lab that generates diverse, usable
candidate hint maps through basic MAP-Elites and Gaussian mutation, preserves
the best candidate per diversity cell, supports live inspection and replay,
returns solver-ready elite hints, and enables comparison against Optuna.
The important outcome is useful floor-plan generation, not archive coverage
alone. CP-SAT is an optional downstream evaluation, not part of the MAP-Elites
objective. No claim of improvement until measured.

Follow the [T-series policy](../../../../docs/experiments/t.md) and
[Lab UI standards](../../../../docs/UI_STANDARDS.md). Keep every experimental
algorithm, dependency, setting, run artifact, test and entry point in T01A.
Use shared Lab profiles, templates, UI, serialization and adapters as consumers.
No change to Core algorithms/contracts, E/P flows, normal installation, database
schema, seed assets, or saved profile schema. Keep the existing optional trial
registration; removing this package and restarting Lab removes its catalogue
entry and routes. Do not promote the experiment to Core in this plan.

## Phase 1 — Full implementation

### 1.1. Inspect and prepare the trial

Read T01A's [README](../README.md), family policy, UI standards and active Core
exports and consumers. Relevant implementations:

- `fpg_lab/integrations/fpg_core/adapter.py`: preprocessing, circulation,
  scoring, candidate-specific specification, solver, Optuna session.
- `fpg_lab/integrations/fpg_core/config_codec.py`: profile validation and
  effective settings; `services/common.py`: profile and template readers.
- `fpg_core.candidate_search.build_candidate_search_targets` and
  `fpg_core.domain`: targets, candidate map, grid, room identities.
- `fpg_core.floor_plan_preprocessing`, `candidate_circulation`,
  `candidate_scoring`, `floor_plan_solver` public interfaces.
- `fpg_lab/ui/components.py`, `ui/result_layout.py`,
  `visualization/figures.py`: existing presentation and plot helpers.
- Read P01A/P02A for behavior and baseline context; do not import their
  experiment flows, UI, replay implementation or persistence models.

Use a focused local package, for example:

```text
t01a/
  README.md
  implementation/README.md
  __init__.py               # optional route/catalogue registration
  requirements.txt          # trial-only dependencies
  config.py                 # validated local settings
  models.py                 # local typed run/evaluation records
  preparation.py            # read inputs, resolve profile, preprocess
  encoding.py               # coordinate slots, initialization, decoding
  evaluation.py             # shared Core evaluation pipeline
  diversity.py              # descriptor definitions and calculation
  search.py                 # archive, emitter, scheduler, Optuna baseline
  runner.py                 # bounded run lifecycle and solver evaluation
  storage.py                # run-local files and replay/summary records
  __main__.py               # independent headless entry point
  ui.py                     # setup and results, split only when useful
  tests/                    # explicit trial-local pytest target
  results/                  # generated, ignored
```

The file split is a guide; do not add unnecessary layers, empty abstractions or
duplicate Core types. Install the PyPI distribution `ribs` (import `ribs`),
not a package named `pyribs`. Target the 0.12 API; pin a verified compatible
release in trial-local requirements (start with 0.12.0), declare NumPy as a
direct local dependency, and document installation from the Lab interpreter.
Reuse Plotly and NiceGUI already installed. No ribs visualization extra needed.
The Lab must start and T01A must show a clear installation message if ribs is
absent; avoid importing it in registration and unrelated pages.

### 1.2. Configuration and preparation

Setup page: select an existing Lab profile and floor-plan template (active
profile/default template where available); show editable request using existing
validation and JSON/editor conventions. Reuse the saved template without writing
back changes. Allow a run from an explicitly supplied request/profile document
through the headless entry point as well. Copy the actual request and resolved
profile into the run before execution. Record profile ID/hash, template ID/name
if used, Core/package versions, project units per metre, local settings and seed.
Resolve a full valid profile through the shared codec (no T01A flow key added to
its shared mapping). Use its existing preprocessing, circulation, scoring and
solver settings. Use Optuna search settings only for the baseline, not as QD
configuration. Perform preparation once per run, using
`FpgCoreAdapter.preprocess(...).result` and its prepared generation
specification, candidate grid and hallway count range.

Local settings, with initial experimental defaults (not validated optimal
values):

| Setting | Initial value / policy |
| --- | --- |
| Search engine | MAP-Elites; Optuna selectable for baseline |
| Max candidate evaluations | 1000 |
| Max search seconds | 60 |
| Batch size | 16 |
| Random seed | 42 |
| Coordinate Gaussian sigma | 1.5 grid-index steps per axis |
| Hallway-count sigma | 1.0 count units |
| Horizontal / vertical bins | 3 / 3 |
| Hallway bins | One per integer from 0 to prepared maximum |
| Final elite count | 5 (or fewer if unavailable) |
| Automatic solver attempts | 0 by default; opt-in top K, bounded by selected elites |
| Solver time | Existing initial solver settings, with explicit separate total budget when enabled |
| Record detailed diagnostics | Off by default; optional for bounded debugging |

Expose common settings directly, advanced settings in a collapsible section.
Validate positive limits, finite sigma, permitted dimensions and candidate
counts, seed, and archive capacity before allocating memory. Use a bounded
capacity (initial safeguard: 10,000 cells; explain if exceeded). No mandatory
quality cutoff beyond existing critical checks; a valid score of zero is usable.
Keep bin counts configurable. Save the effective values, not just defaults.

### 1.3. Fixed-length candidate representation and initial generation

For each prepared request, construct one stable ordered slot list using the
public target builder and prepared room IDs/types: ordinary rooms first,
then all possible hallway IDs in their prepared order. Preserve identity;
never let a coordinate parameter refer to a different room. Validate targets
and capacity using the prepared grid and allowed hallway range.

Encode one complete arrangement as
`[x1, y1, ..., xN, yN, hallway_count]` of length `2N + 1`.
Each x/y is a continuous **grid index** in the fixed prepared interior axis
range `[1, node_count - 2]`; the grid's coordinate method converts to project
units. These are stable spatial parameters, not ranks in a changing list of
available nodes. Retain max hallway slots; activate only the first rounded
count slots. If an axis or hallway count is fixed, use the constant with zero
mutation on that coordinate (handle fixed bounds explicitly if the library
requires it).

Initialize uniformly and reproducibly with NumPy's seeded generator: choose
an allowed integer hallway count uniformly, sample distinct interior nodes
without replacement for all reserved room slots, and convert node indexes
into vector entries. Never draw edge nodes or exceed the prepared capacity.
Generate a new batch whenever the archive is empty, within the same budget.

Decode any proposed vector:
1. Reject malformed/non-finite vectors as explicit invalid inputs; bound
   finite coordinates to the allowed interior interval and round using one
   documented deterministic convention (nearest integer, half up).
2. Round/clamp the hallway count and activate the correct stable slots.
3. Resolve collisions in stable slot order; preserve an available preferred
   node, otherwise choose the nearest unused interior node by physical
   squared distance, tie-break by fixed (x-index, y-index) order. Repair only
   active points, not inactive slots. Use a bounded search of available nodes.
   No extra hard minimum separation rule beyond existing Core requirements;
   approximate room footprint overlap is already evaluated by scoring.
4. Create Core CandidatePoint values with `hint_index=1` and a CandidateMap
   using the exact prepared grid. Validate canonical room identities and
   constraints; no independent grid, units or candidate types.

Keep the original numeric proposal unchanged for archiving; decoding is
deterministic and returns the actual raw map. Circulation may remove or
consolidate hallway hints; this must never shrink/rewrite the proposal vector.
Record raw/retained hallway counts and repair count. Do not optimize inactive
slots or introduce caching until measurements justify it.

### 1.4. Reuse the candidate evaluation pipeline

One engine-independent function evaluates a raw CandidateMap:
- Run shared adapter circulation with the prepared context, preserving the
  raw map and obtaining the refined map, final routes and retained hallway
  traffic. Do not rerun circulation for diversity or visualization.
- Build the candidate-specific specification for the cleaned candidate through
  `generation_specification_for_candidate`. This is the paired solver input.
- Call existing candidate scoring with the **full original preprocessed
  specification** (not the reduced solver specification), circulation result
  and configured evaluators. Preserve existing settings and score scale.
- Check `passed_critical_checks` explicitly. A critical failure or recognized
  candidate rejection is unusable, even if the numeric score looks acceptable.
  A valid zero score remains usable. Retain reason and available diagnostics.
- Unexpected evaluator exceptions, invalid configuration and contract errors
  are execution failures, not ordinary rejected candidates. Stop the run with
  stage and error details; keep completed observations.
- For usable candidates compute diversity from the refined map (section 1.5).
  Keep the evaluations independent: diversity must not require an enabled
  scoring evaluator or DEBUG-only data. Reuse production circulation fields.
- Return a typed record with evaluation ID, original vector (QD only), raw
  and refined maps, circulation result, score, critical-check status, measures,
  candidate-specific spec, timings and rejection/error information. Baseline
  uses the same function and rules. Use production mode normally; detailed
  evaluator diagnostics only when opted in.

Veranda/garage front location and exposure, spatial occupancy, functional
group purity, route quality and all existing configured evaluators remain
quality criteria. No extra diversity axis or automatic hardening of these
preferences. Scoring ranks within each diversity cell.

### 1.5. Candidate diversity — initial agreed dimensions

Use three independent descriptors, not quality scores. Mirrored left/right
arrangements are intentionally distinct, and retained hallway counts are
distinct. Use only public/private functional group positions for the spatial
descriptors. The initial group mapping below is an experimental engineering
default; keep it explicit in local config and record it in every run.

- Public: living room, dining room, kitchen.
- Private: bedroom, attached bathroom.
- Exclude common bathroom (ambiguous/shared), garage, veranda and hallway
  from group centroids. Their quality evaluators remain active as configured.
- Equal weight per retained room identity; compute the mean of its hint
  coordinates if a room ever has multiple hints. No room area weighting.
- Front is y=0 in the current Core scoring convention; increasing y points
  toward the rear. x increases left to right when looking from the front.
  Use full prepared floor width/length, not the occupied bounding box.

Let P = centroid(public group) and R = centroid(private group).

| Descriptor | Calculation | Initial range / cells |
| --- | --- | --- |
| Horizontal | (R.x - P.x) / floor width | [-1, 1], 3 equal bins: left / centered / right |
| Vertical | (R.y - P.y) / floor length | [-1, 1], 3 equal bins: front / middle / rear |
| Hallway count | Count distinct retained hallway IDs in refined map | [-0.5, max + 0.5], max + 1 bins |

For 3 spatial bins the boundaries are -1, -1/3, +1/3, +1. Use library
boundaries for actual assignment; labels describe relative location, not
absolute location on land. Show numerical measures as well as labels.
For custom subdivisions, display numeric intervals and directional labels.
Clip only tiny floating roundoff at descriptor boundaries; an unexpected
out-of-range result is an error rather than silently changing its meaning.
The hallway descriptor includes 0 because circulation may remove hallway
hints; the solver-ready specification can still reject an unusable result.
Capacity is 3 x 3 x (maximum + 1) for default spatial settings (36 if max=3);
some cells may be unreachable, and coverage refers to theoretical capacity.

If a request lacks one group entirely, both relative-position descriptors
are inapplicable: make each corresponding dimension one bin with [-1,1]
range and use 0, display N/A instead of pretending centered. Determine this
once from the prepared request. Missing individual optional room types do
not invalidate a nonempty group. If an expected group disappears unexpectedly
during refinement, treat it as a contract error. A zero maximum hallway
count is represented by one bin [-0.5, 0.5].

Keep descriptors configurable independently of scoring. Small local
functions with named outputs, ranges and bin definitions are sufficient;
no general plugin framework. Do not introduce bedroom compactness or
kitchen-specific descriptors into the initial archive. They may be measured
later if useful.

### 1.6. MAP-Elites integration

Use pyribs `GridArchive`, one `GaussianEmitter` and `Scheduler`. Set archive
dimensions/ranges from section 1.5 and the prepared request. Set
`threshold_min=-1.0`, `learning_rate=1.0`, objective equal to the existing
0..100 quality score, and `qd_score_offset=0.0`. Use a scalar integer
`evaluation_id` extra field (e.g. `extra_fields={"evaluation_id": ((), np.int64)}`)
to associate an elite with the exact evaluated/refined record; do not recover
it by comparing floating vectors or reevaluating circulation.

Create deterministic independent seeds from the run seed for initialization,
archive and emitter. Supply valid initial random vectors and bounds; use
per-dimension sigma in grid steps/count units. Standard GaussianEmitter
samples archived solutions and mutates their numerical coordinates. Use
its public interface; no private RNG, archive internals or hand-built second
optimizer. Because a fixed initial_solutions array repeats when the archive
is empty, recreate the emitter and scheduler against the SAME archive with
fresh initial vectors and a derived seed before each subsequent empty-archive
batch. Resize the last batch to remaining evaluation budget by constructing
a smaller emitter/scheduler against that archive if necessary; never ask
again without resolving a pending batch. Preserve archive state.

Loop:
1. Check cancellation, time and remaining evaluation count.
2. Ask for a bounded batch; preserve exact vector order.
3. Evaluate each vector sequentially at first. Increment the evaluation
   budget for every started evaluation, including rejection or failure.
4. Prepare aligned objectives, measures and IDs for the full asked batch.
   Recognized unusable candidates use objective -1 and finite in-range
   placeholder measures. Do not confuse placeholders with real diversity
   results; they must never enter the archive. If time/cancellation interrupts
   a batch, mark unevaluated rows internally as skipped and tell them with
   the same rejection sentinel so completed usable results are retained.
   Skipped rows do not count as evaluated and are not presented as candidates.
   Do not continue after unexpected execution failure; keep completed results
   where possible and report the failure, never convert it to rejection.
5. Call `scheduler.tell(objective, measures, evaluation_id=ids)` once in
   the original order. Derive current archive cells using public archive
   data and index conversion. Use batch mode. Snapshot before/after each
   committed batch and compare retained evaluation IDs. Identify actual new
   cells and replaced elites from final batch winners; candidates that do
   not survive the batch are not labelled retained. Use archive state as
   authority; never infer insertion simply from a candidate score.
6. Persist observations, publish a bounded snapshot of progress and continue.
   Record empty-archive retries, evaluated/usable/rejected/failed/skipped
   counts, throughput, occupied cells, best/mean elite score, QD score
   (sum of elite objectives here), and stage timing. Coverage = occupied
   / theoretical capacity. Keep no-elite best score null, not zero.

No unbounded search, no automatic dimension growth, no fixed score threshold
for stopping. A deadline is cooperative: check monotonic time before asking
and between candidates/stages; allow an already-running Core call to finish
or stop at its supported limit. Do not claim a hard deadline or immediate
cancellation. Record actual elapsed time and stop reason. Use a separate
solver budget. Stop normally when either search budget is reached. Cancellation
keeps completed observations/elites, while execution errors remain failed.
If no usable candidate exists at normal termination, report controlled
no-usable-candidate outcome with no fabricated elite. Return best elite first
and top K from distinct occupied cells; order by score descending with stable
cell-index tie-break. Do not select a rejected candidate or duplicate cell.
No archive-based diversity guarantee beyond the chosen descriptors.

### 1.7. Solver and baseline

Provide selected-candidate inspection and optional CP-SAT initial solve
using the same shared adapter and candidate-specific specification paired
with the refined map. Return a portable hint map export following shared
`hint_map.validate_export`, with request, specification, cleaned candidate
and project units per metre. Verify exported candidates can be loaded in
existing compatible workflows without altering those workflows.

Solver evaluation runs after search or on explicitly selected elites, not for
every candidate. Use existing initial solver settings and statuses; persist
actual feasible/infeasible/unknown/timeout/error outcomes and solver duration,
with geometry only when returned. Respect configured solver limits and remaining
separate solver budget. Limit attempts to top K / selected elites. Do not
treat UNKNOWN or timeout as proven infeasible. If full post-processing/openings
are later wanted, use existing Core pipeline separately; not required here.

Offer Optuna baseline using the existing adapter's incremental
`create_candidate_search` (or its public Core session with run-local seed
override). Apply the identical preprocessing, circulation, scoring, critical
checks, measures, timing and result recording. Record score feedback and
usability using public session contract. Use local copy of resolved search
settings for seed/budget; do not mutate shared profile. Baseline keeps its
own search behavior; bin its evaluated usable candidates into an observation
archive using the same descriptor ranges, best-per-cell rule and counts, but
do not feed that archive back into Optuna. Compare equal candidate-count
budgets and elapsed-time budgets separately; same request, profile, seed,
and downstream solver policy. Report actual counts and evaluation/solver
times. No large benchmarking campaign in this implementation phase.

### 1.8. Run management, storage and headless interface

Trial owns a small bounded background execution mechanism. Reuse shared
executor utilities if appropriate, but never add T-specific logic to
LabRuntime, P01 jobs or main DB. Worker does not touch NiceGUI widgets or
hold database sessions during computation. Read/snapshot Lab inputs before
execution; use immutable copies or synchronized snapshots to communicate
progress. One active run per trial initially; stop/cancel via a cooperative
signal. Cleanly handle Lab shutdown; close workers and flush observations;
do not leave falsely running records on restart. Avoid unrestricted solver
submission and concurrent edits to the same run directory.

Store under ignored `results/<run_id>/` relative to the trial package,
independent of process working directory. Prefer small versioned JSON
manifest, JSONL candidate/iteration records and compact archive snapshot or
equivalent simple format. Write metadata/snapshots atomically, append traces
in a single worker, and avoid duplicating large geometry and routes in live
updates. Persist at least every evaluated candidate's ID, raw/refined
positions, score/status, measures, timing, archive outcome, and usable
candidate solver inputs (or stable references); record route data needed for
replay and full diagnostic details only when enabled. One run snapshot must
be sufficient to restore elite IDs, scores, measures and solver inputs
after restart without rerunning evaluation. Preserve early successful
observations on failed/cancelled runs. Bound UI lists and paginate/read
records on demand. Do not persist generated artifacts to git.

Provide `python -m fpg_lab.t_series.t01a --help` from Lab directory with
documented run and comparison options, a profile/template ID or standalone
input files, local config overrides, budget/seed, output location, and optional
solver attempts. Use the same runner/evaluation and storage as UI; do not
duplicate logic or modify the E/P CLI. Print concise run summary and path;
use meaningful failure exit code and cancellation. Add a compact local
research-state note to README (status, known observations, next question),
without claiming unmeasured results.

### 1.9. UI — setup, live, archive, replay, comparison, statistics

Retain current Lab identity, NiceGUI/Plotly, shared `shell`,
`action_button`, `ResultWorkspace`, room palette, existing figure helpers
and desktop-first layout. Extend T01A's optional registration with exact
setup/result routes before generic E/P routes. Replace placeholder catalogue
description when executable. Use actual data; no invented live values.

**Setup** (`/experiments/t01a`): existing profile/template pickers,
request preview/editor, search-engine toggle, primary budget controls
(seed, evaluations, duration), collapsible archive/mutation settings, optional
solver limits and diagnostics. Show archive dimensions/capacity once prepared
(if a cheap preview is available) or on run start; distinguish unknown from
zero. Validate errors visibly. Run is enabled only when inputs/dependencies
are available; prevent duplicate starts. Recent run list links to saved results.

**Result workspace** (`/experiments/t01a/runs/<run_id>`): persistent
right sidebar for run progress, controls and selected-item context; main
workspace uses compact view switch. Default Live while running, Archive when
opening a completed run. Do not reset a user's manually selected view or zoom
during refresh. Support keyboard focus and meaningful empty/error states.
Keep front at bottom (y=0), consistent geometry scale and colors in every map.

- **Live:** dominant current hint canvas; toggle raw/refined, routes and
  estimated footprint overlays when available. Show room IDs, candidate
  evaluation ID and status. Reveal removed hallway positions as ghosts
  or fade-outs based on actual raw/refined differences. A subtle transition
  between displayed snapshots is visual interpolation, not proof of one
  parent's mutation; do not fabricate parent lineage. If approximate circles
  are not available in production, show them only from real DEBUG scoring
  details or a supported shared footprint calculation, never invented sizes.
  Right panel: evaluated/budget, elapsed/limit, throughput, usable/rejected,
  coverage and best score, stage and archive event, cancel. Compact quality/
  coverage history. Use throttled polling/snapshots (initially 4 Hz maximum
  for live plots), coalesce high-rate changes and avoid blocking search for
  animation. Use restrained visual updates, optional reduced/no-motion view.
- **Archive (main distinctive view):** 2D heatmap for horizontal x vertical
  bins, one selectable slice per retained hallway count. Axes use actual
  ranges/labels, front-to-rear orientation consistently labelled. Empty cells
  neutral, occupied cells colored by actual 0..100 objective on fixed scale.
  Display scores/legend, theoretical coverage and selected-cell details.
  Click cell to inspect exactly its current elite, raw/refined map and
  evaluators; expose compare, portable export and optional solve. Preserve
  selected cell when replaced and clearly show updated ID. Pulse newly
  occupied/replaced cells only on observed changes; do not pulse rejected
  candidates. No 3D renderer needed.
- **Replay:** scrub saved evaluation sequence, play/pause/previous/next,
  speed selector (e.g. 0.5x, 1x, 2x, 4x), raw/refined toggle and optional
  routes. Show actual ID, score, measures, archive event and timing.
  Archive replay can use recorded batch commits rather than inventing
  intermediate states. Replay is read-only and independent of search.
  Follow shared replay conventions without importing P01A UI internals.
- **Compare:** select up to three occupied cells (possibly across hallway
  slices). Side-by-side same-scale hint maps, scores, descriptor values,
  retained hallway count and per-evaluator scores. Compare raw/refined
  consistently, provide inspection/export/solve for selected candidates.
  If solver result exists, show its actual plan and status in appropriate
  view. No generated room rectangles before CP-SAT.
- **Statistics:** compact tables and charts for best quality, mean elite
  quality, coverage/QD score over time/evaluations, outcome counts and
  per-stage timings; show solver attempts and feasibility with correct
  denominators. Baseline comparison uses equivalent settings and records
  actual budgets and time-to-first-feasible (including search and solve).
  Do not plot synthetic progress or misleading coverage comparisons when
  different descriptors/configurations were used.

Reuse existing plot primitives and semantic colors; select state, run status,
room palette and score color scales remain distinct. Avoid oversized cards,
redundant subtitles, unnecessary effects or unrelated redesign of Lab.
Keep layout usable at standard desktop widths 1280/1440 with dominant main
workspace and narrower scrollable context. Advanced parent-to-offspring
animation requires true lineage data; default GaussianEmitter does not
expose a parent ID through its usual ask result. Do not customize internals
solely for that visual effect. Raw-to-refined and archive animations are
sufficient for initial implementation.

### 1.10. Documentation and handover

Update T01A README with exact dependencies, UI/headless commands, defaults,
measure definitions, budget semantics, result file locations, removal
instructions, limitations and status. Update only the catalogue entry/related
docs needed to reflect a runnable trial. Keep all T01A implementation local.
Do not change the Core manifest, public API, or add project-wide settings.
No new GitHub Actions or broad benchmark scripts. Keep a short implementation
summary including deviations from this plan. Proceed to Phase 2 after all
implementation packages are complete.

## Phase 2 — Focused validation

Purpose: confirm the implementation runs, actual values and associations are
correct, and obvious errors are absent. The user will perform broader visual
and research evaluation. Do not run a full Core/Lab suite, large experiments,
repeated expensive checks after every file, broad browser matrices, extensive
performance benchmarks, or architecture audits. Use the Lab interpreter and
an isolated test DB or read-only snapshots. Execute a compact set once after
implementation; rerun only affected checks if fixes are required.

1. **Cheap checks:** import/compile changed modules; run targeted lint if
   available. Run repository-required docs checker and API manifest check
   (no API change expected). Verify optional registration when absent using
   the existing focused registration test. Confirm no mandatory ribs import
   on Lab startup, no shared schema/profile changes.
2. **Small deterministic checks** (trial-local tests in a single invocation):
   encode/decode valid interior unique nodes, preserve IDs, correct hallway
   slot count, fixed bounds/repair reproducibility; known mirrored and
   front/rear group positions map to different correct bins; hallway counts
   map to integer cells; missing groups handled; use synthetic inputs to
   check that a rejected candidate cannot enter an empty cell, valid zero
   can, higher score replaces lower within the same cell, distinct cells
   retain different elites, tie does not overwrite, and elite IDs resolve
   to the matching refined result. Exercise an all-rejected initial batch
   with fresh random retry, a truncated budget and cancellation handling.
   Verify objective/measure/ID ordering and no NaN, out-of-range values,
   skipped rows counted as evaluated or fabricated results.
3. **One bounded real smoke run:** choose an existing representative prepared
   template/profile or a suitable real Core fixture; use a small budget
   (e.g. 32 evaluations, 2 batches, short deadline; extend once if necessary
   to see a usable result and record the actual budget). Run actual
   preprocessing, random decode, circulation, scoring, descriptors and
   archive updates. Inspect stored values, counts, score range, matching
   retained room IDs/spec, and best elite; if the run has no usable
   candidate, verify controlled failure and report the limitation rather
   than pretending the run passed the usable-result check. If usable, export
   one elite and exercise one bounded CP-SAT solve. Confirm returned
   status/geometry handling, not that every candidate must be feasible.
   Run a small Optuna baseline with the same inputs, not a full benchmark.
4. **One UI smoke check if environment supports it:** start Lab, open T01A
   from homepage, select template/profile, run small search and inspect
   Live, Archive slice/cell, Replay, Compare and Statistics; cancel or
   reopen a recorded run. Check that views show consistent real values,
   no traceback, and missing/empty states are readable. Confirm one E/P
   route remains registered without running an expensive E/P experiment.
   No elaborate visual QA; user will evaluate layout and animation.
5. Fix actual issues found. Report exact commands, actual outputs/results
   and outstanding limitations. Do not claim runtime/browser checks passed
   if execution environment is unavailable. Do not optimize algorithms
   or change the agreed diversity design solely to obtain a feasible
   smoke result.

## Completion criteria

- T01A runs independently with existing profile/template/preprocessing inputs.
- Search respects configured budgets, preserves elite identity and returns
  valid solver-ready candidates or a clearly reported failure.
- Three chosen diversity dimensions are computed from refined candidates
  and all current quality scoring remains independent.
- UI and headless entry points use the same runner and recorded results.
- No Core/E/P implementation or shared schema depends on T01A.
- Focused validation complete to available environment; remaining tuning
  and architectural effectiveness assessment explicitly deferred to research.

## References

- [Core candidate scoring](../../../../../docs/reference/candidate_scoring.md)
- [Core candidate circulation](../../../../../docs/reference/candidate_circulation.md)
- [pyribs GridArchive](https://docs.pyribs.org/en/stable/api/ribs.archives.GridArchive.html)
- [pyribs GaussianEmitter](https://docs.pyribs.org/en/stable/api/ribs.emitters.GaussianEmitter.html)
- [pyribs Scheduler](https://docs.pyribs.org/en/stable/api/ribs.schedulers.Scheduler.html)
- [ribs distribution](https://pypi.org/project/ribs/)
