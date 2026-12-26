# MA1 floor-plan constraint optimization audit

These notes describe a historical investigation. Phase 1 removed the generated
result and verification files while keeping the methodology and reproduction inputs.

**The review found and implemented real equivalent constraint formulations, but no consistently better default was established on the tested cases.** In fresh single-worker confirmation, the three shortlisted formulations improved the final original-objective penalty in 3/6, 2/6 and 4/6 matched cases respectively; each also regressed elsewhere. Adaptive room-area-table testing improved 4/6 but used more memory and regressed in both measured refinements. Rules, scoring and production source remain unchanged. This folder contains the working candidates, complete constraint audit, reproducible comparisons and negative evidence.

## Purpose and boundary

Find ways to make **initial floor-plan solving** faster while preserving its hard rules, exact scoring, coordinate precision, room identities, configurable capabilities, and room for diverse layouts. Review refinement-related semantics where the same helpers are shared. Opening generation is outside this investigation.

All experiments, candidate implementations and evidence live in this disposable MA1 documentation directory. Canonical Core/Lab source and stored profiles remain unchanged. The candidate installers temporarily replace functions inside a benchmark process; they are not production integration code.

Source reviewed: `feature-a` at `8ca1cbf3c6b677981b59ee9d41060836133bcee6`; the solver implementation is unchanged from `5a1890bdb8a90d78ca018c943446d693ea932246`. Exact candidate and input hashes are retained with run records. Saved snapshots 103 and 108 provide the two development requirements; fresh seeds and additional average/no-veranda inputs are used for confirmation.

## What the investigation established

- **The mathematical formulation was examined, not only solver parameters.** Equivalent implementations were built for exposure existence, overlap/contact calculations, shared-wall scoring, exact integer ratios, route distance, exact bathroom pairing, hallway definitions, and room-area relations. Redundant packing capacities were also tested as a propagation hypothesis.
- **Model construction is concentrated.** Case 103 has 6,877 variables/12,947 constraints; case 108 has 9,203/17,464. Hard exterior exposure contributes 3,724/7,456 and 5,246/10,500 respectively. Soft shared-wall scoring contributes 1,576/2,408 and 2,058/3,138. These are pre-presolve counts in build order, not per-rule native runtime attribution.
- **Equivalent does not automatically mean faster.** Several reductions produce mixed search results, and some added propagation makes this workload worse. Fresh serial confirmation retained those mixed outcomes; model size or one favorable seed does not justify a universal default.
- **Exact model preservation and architectural acceptance are different checks.** A new encoding can preserve every rule and score while a time-limited search finds a different compromise between preferences. The report retains component and geometric changes rather than treating a lower total as proof that every aspect improved.

## Practical decision

These counts mean a **lower final solver penalty at the same budget**, not a
reduction in actual application run time. Every other measured comparison in
these groups had a higher penalty; none was hidden from the tables.

| Candidate | Initial, one worker | Initial, two workers | Same-start refinement | Assessment |
| --- | --- | --- | --- | --- |
| Exact route + ceiling arithmetic | 4/6 better | 1/2 better | 1/2 better | Useful mathematical lead; mixed search behavior prevents unconditional adoption. |
| Compact shared projections | 3/6 better | 1/2 better | 1/2 better | Smaller geometry model and some strong gains; retain as an experimental candidate. |
| Exact room-area tables (adaptive) | 4/6 better | 1/2 better | 0/2 better | Higher memory and refinement regressions make a common default premature. |
| Broader contact reuse | 2/6 better | 0/2 better | 0/2 better | More sharing was not a consistent improvement over either control or compact projections. |

Keep the production default for now under the requested quality-preservation
requirement. The implementations and proofs are available for focused local
integration/confirmation without repeating the audit. This investigation does
not establish the maximum achievable speedup or rule out further optimization.

## Complete constraint coverage

The inventory covers **all 14 hard registrations and all 11 soft registrations**, their common helpers, preparation, and the three active MA1 substitutions. “Inactive” below means not exercised by the saved initial profiles; its implementation was still reviewed. Detailed semantics and per-rule model counts are in the linked audits.

### Hard rules

| Registration | Saved initial-profile activity | Review outcome |
| --- | --- | --- |
| `bathroom_hallway_shared_wall` | Active | Preserve main-side/extra-contact allowance; share repeated exact projections and contacts. |
| `aspect_ratio` | Active; MA1 replacement | Keep compact directional inequalities, garage minimum length, and both veranda orientations. Exposure helpers account for most auxiliary work. |
| `room_relations` | Active; MA1 replacement | Preserve ID-specific AND/OR contacts and kitchen/dining/living routes. Test an exact linear integer-disk formulation of the 40-unit travel limit. |
| `attached_bathroom_pairing` | Active | Replace expanded equality tests with direct exact equality and shared axis tests; retain fully reified one-to-one physical pairing. |
| `minimum_coverage` | Active, 80% in saved cases | Already one compact linear row; retain unchanged. |
| `hallway_connectivity` | Active; MA1 replacement | Preserve direct living access or one intermediate hallway plus a destination-room contact; do not replace it with different graph connectivity semantics. |
| `hallway_dimensions` | Active | Reuse identical non-hallway room envelopes; retain width/orientation, optional presence and configurable span limits. |
| `hallway_shared_wall` | Active | Reuse exact contact calculations; keep face coincidence and the 20-unit cap. |
| `exterior_wall_exposure` | Active | Test positive hard existence witnesses and exact comparison reuse. Negative predicates and soft scores remain exact. |
| `front_wall_setback` | Active | Keep the presence-aware frontmost-room reference and linear setback rows. |
| `living_room_front` | Configured, no-op with veranda | Review conditional minimum-or-full-wall exposure; the no-veranda confirmation input exercises this path. |
| `hallway_parallel_overlap` | Active | Reuse geometric orientation and remove duplicate cap rows/pair helper variables; keep limits on offset parallel halls. |
| `boundary_placement` | Not configured | Already compact equalities; retain public capability and profile behavior. |
| `fully_shared_wall` — hard | Not configured as hard | Preserve supported side/group/tolerance behavior. MA1 instead uses the separate soft registration. |

### Soft preferences

| Registration | Saved initial-profile activity | Review outcome |
| --- | --- | --- |
| `room_size_relations` | Active | Preserve extrema, capacity-based normalization and nested rounding; exact ceiling alternatives are eligible. |
| `room_relations` | Active | Small incremental cost; preserve soft kitchen–dining contact and one-way adjacency semantics. |
| `floor_cluster_position` | Outer weight nonzero, both internal multipliers zero | Safe early-zero construction shortcut after validation; no material standalone timing claim. Nonzero modes remain supported. |
| `room_center_line` | Outer weight zero | Builder already skips it. Reviewed, but not an active initial bottleneck. |
| `dead_space` | Active | Preserve the ratio of unused area to the present-room bounding envelope; test exact arithmetic only. |
| `hallway_efficiency` | Active | Share exact geometry across consumers; preserve current area/perimeter ratio, absence, bounds and rounding. |
| `bathroom_depth` | Active | Already small; preserve center-based depth and initial/refinement weight difference. |
| `exterior_wall_exposure` | Active | Retain exact rule-level penalties, negative predicates and presence semantics; do not negate a one-way witness. |
| `fully_shared_wall` — soft | Active; weight 2 initial, 4 refinement in saved snapshots | Test equal-denominator grouping and best-contact-per-axis algebra, preserving every wall-group choice and no-contact penalty. |
| `room_orientation` | Active | Already tiny; keep a preference rather than imposing a preferred orientation as a hard rule. |
| `seed_stability` | Absent initially; used in refinement | Review exact movement/size averaging and tolerances. Initial benchmarks do not establish refinement speed or stability improvement. |

### Structural invariants also reviewed

Containment, endpoint equations, exact room area, minimum and maximum dimensions/area, X/Y/ANY width-axis meaning, mandatory/optional intervals, hallway selection cardinality, global `NoOverlap2D`, minimum hallway axes, integer scaling/rounding, room IDs, preparation validation, hints versus hard seed tolerances, and infeasibility assumption guards.

Native `NoOverlap2D` remains in every candidate. No room ordering, fixed hallway count, coordinate coarsening, ID merging, disabled preference, lower objective weight, or shortened time limit is used to manufacture an improvement.

## Actual equivalent formulations tested

| Family | Mathematical change | Measured interpretation |
| --- | --- | --- |
| Positive hard exposure | One free integer segment start plus blocker exclusions replaces enumeration of every candidate gap. | Reduces construction substantially; development search effects vary. Some selected layouts reveal an existing partial-front-exposure policy gap. Not promoted. |
| Exact comparison reuse | Canonical affine predicates and their integer complements share one exact Boolean per model. | Smaller model, mixed bounded-search outcomes. Not a universal speed claim. |
| Compact projection and reuse | `min(end)−max(start)` becomes the minimum of four affine differences; nonnegative clamp retained. Identical pair-axis values are shared. | Single-worker confirmation: better final penalty in 3/6 cases, with 3 common-target misses. No uniform gain. |
| Full exact contact reuse | Hallway efficiency and shared-wall consumers reuse coincident-face contact amounts, including reverse pair traversal. | Additional reduction beyond projection reuse. Single-worker confirmation: better final penalty in 2/6 cases, with 4 common-target misses. No uniform gain. |
| Shared-wall objective grouping | For equal positive denominators, move the minimum before the ceiling division. | Fewer divisions (103:78→41; 108:87→44), but mixed/failed development searches. Arithmetic reduction alone is insufficient. |
| Shared-wall best-axis algebra | Select the larger of opposite-side contact amounts where group choices make that equivalent. | Exact scoring with defensive fallback for zero-minimum dimensions; strongly seed-dependent development behavior. Not selected merely because it is simpler. |
| Exact ceiling alternatives | Express `q=ceil(n/d)` as `n≤q×d≤n+d−1`; linear when d is constant, exact product when variable. | Mixed primitive-level search effects. Combined with the route hull, better final penalty in 4/6 single-worker confirmation cases and worse in 2/6. |
| Exact travel disk | Integer convex hull of `dx²+dy²≤R²` replaces route square products with guarded linear facets. | Preserves the existing Euclidean integer-grid distance. The combined route/ratio result is favorable in 4/6 single-worker cases, not universally favorable. |
| Exact bathroom pairing | Direct two-way equalities and shared overlap tests replace repeated expanded predicates. | Fewer auxiliaries; mixed development improvement. Ordinary one-way adjacency is not a substitute. |
| Hallway cleanup | Share repeated span/orientation definitions and remove duplicate caps. | Equivalent, small model reduction; favorable and unfavorable quality outcomes across seeds/cases. |
| Structural area tables | Exact `(width,length,width×length)` tuples replace room-area products, with optional zero tuple and bounded original-code fallback. | Native memory/presolve expansion is a tradeoff; current development measurements do not justify assuming it is preferable on a small VM. |
| Redundant cumulative capacities | Add axis capacities implied by containment and non-overlap; keep original packing constraint. | Development results were worse in tested cases; no promotion. Extra implied constraints are not automatically helpful. |

These distinctions matter: an equivalent formulation with weak or mixed performance is not a relaxed architectural rule. No preference was intentionally downgraded to obtain speed. Different returned compromises under the unchanged objective are reported separately.

## Fresh single-worker confirmation

Six control runs and 18 candidate runs were completed sequentially under the same inputs, seed, one search worker and 30-second limit within each matched case. All 24 returned **FEASIBLE**; none proved global optimality. Seeds 73 and 101 are distinct from the development seeds. Cases include the two saved requirements plus average and no-veranda requirements. Exact runs are named `confirm_*` in the archived evidence and the complete matched [reproduction manifest](reproduce_manifest.json).

These are source-preserving formulation comparisons. Lower objective penalty is better; it is not a 0–100 architectural quality score.

### Final penalty at the same 30-second budget

| Case / seed | Control | Compact projections | Shared contacts | Route hull + ceilings |
| --- | ---: | ---: | ---: | ---: |
| 103 / 73 | 67.98 | 94.64 | 75.27 | 38.20 |
| 103 / 101 | 98.61 | 88.45 | 94.62 | 38.52 |
| 108 / 73 | 504.61 | 99.94 | 240.03 | 209.74 |
| 108 / 101 | 108.30 | 174.08 | 130.93 | 227.77 |
| average / 73 | 21.95 | 29.09 | 31.74 | 56.46 |
| no veranda / 73 | 66.15 | 47.58 | 67.03 | 38.97 |

| Candidate | Lower final penalty | Earlier first feasible plan | Reached control's final target | Missed control's final target |
| --- | ---: | ---: | ---: | ---: |
| Compact projections | 3/6 | 5/6 | 3/6 | 3/6 |
| Shared contacts | 2/6 | 4/6 | 2/6 | 4/6 |
| Route hull + ceilings | 4/6 | 4/6 | 4/6 | 2/6 |

The control is better than all three candidates on case 108/seed101 and average/seed73. The route/ceiling combination improves four cases but cannot be recommended as an unconditional replacement from this evidence. Projection/contact reuse often finds a first plan earlier, but that does not reliably produce a better final plan.

### First feasible plan, seconds

| Case / seed | Control | Compact projections | Shared contacts | Route hull + ceilings |
| --- | ---: | ---: | ---: | ---: |
| 103 / 73 | 14.58 | 2.93 | 5.86 | 11.13 |
| 103 / 101 | 10.31 | 9.57 | 5.21 | 9.16 |
| 108 / 73 | 14.02 | 5.90 | 18.32 | 23.01 |
| 108 / 101 | 13.84 | 12.85 | 16.45 | 10.69 |
| average / 73 | 2.41 | 2.56 | 1.74 | 3.93 |
| no veranda / 73 | 4.98 | 3.18 | 3.15 | 3.79 |

### First reached the matched control's final penalty, seconds

The target for each row is the control's final penalty in the first table. A miss remains a miss; no average or speedup is computed only over successful hits. The control column records when the control first reached its own final incumbent, which can be earlier than its 30-second stopping time.

| Case / seed | Control | Compact projections | Shared contacts | Route hull + ceilings |
| --- | ---: | ---: | ---: | ---: |
| 103 / 73 | 27.54 | Miss within 30 s | Miss within 30 s | 14.99 |
| 103 / 101 | 29.51 | 23.91 | 23.99 | 10.59 |
| 108 / 73 | 22.25 | 21.94 | 26.00 | 23.01 |
| 108 / 101 | 27.39 | Miss within 30 s | Miss within 30 s | Miss within 30 s |
| average / 73 | 17.94 | Miss within 30 s | Miss within 30 s | Miss within 30 s |
| no veranda / 73 | 27.50 | 17.39 | Miss within 30 s | 15.57 |

For example, on case 108/seed73, shared contacts and route/ceilings both finish with a substantially lower penalty than the control, yet first reach its final target **later** than the control itself. On case 103/seed73, projections find a first plan much earlier but never match the control's final penalty within the limit. These are different performance outcomes and must not be collapsed into one speedup headline.

Every run still uses approximately 30 seconds of native solve time. The recorded common-target times are retrospective search-progress measurements; no new production stopping criterion or shorter time limit was deployed. Targets derived from a known control are not automatically available for a new user's requirement set.

The projection/contact cases reduce some native memory costs, but process RSS is not a complete VM budget. Use results_summary.csv for per-run CPU/memory/build statistics and `evidence.zip` (in the downloadable audit bundle) for original logs, results and process ledgers. These six cases do not establish distribution-wide quality, diversity, or reliability.

## Two-worker and refinement transfer

These are additional matched checks, not independent evidence of deployment on
a two-vCPU/2 GB VM. Every pair keeps the same worker count, seed 73, input and
profile. Lower final penalty is better. The area-table column was added in the
adaptive follow-up described below.

### Initial solve, two workers, 30 seconds

| Case | Control | Compact projections | Shared contacts | Route + ceilings | Area tables (adaptive) |
| --- | --- | --- | --- | --- | --- |
| 103 | 56.980 | 18.530 | 85.290 | 54.010 | 36.850 |
| 108 | 40.330 | 46.750 | 58.230 | 103.910 | 74.230 |

All runs retain the 30-second cap. Two-worker search changes the rankings;
single-worker gains cannot be assumed to transfer. Each case has only one
two-worker attempt per formulation, and parallel search timing is variable.

### One refinement pass, one worker, 10 seconds

| Case | Control | Compact projections | Shared contacts | Route + ceilings | Area tables (adaptive) |
| --- | --- | --- | --- | --- | --- |
| 103 | 62.386 | 57.093 | 64.381 | 49.352 | 93.751 |
| 108 | 141.687 | 143.475 | 145.250 | 143.235 | 145.250 |

Each row starts from its exact same saved initial floor plan. This tests one
refinement pass with the original refinement profile, including seed stability
and hard tolerances; it does not run or certify the full multi-pass pipeline.
Refinement penalties have different weights from initial generation and must
not be compared with the initial-score tables. Geometry movement can still
change: for case 103, the original raw seed-stability penalty is 356, versus 503
for projections and 632 for route/ceilings, despite lower total penalties.

## Adaptive room-area follow-up

Exact area tables improved both development comparisons and both initial
seed-101 follow-ups. That justified completing the remaining four confirmation
cases and matching worker/refinement checks. This was an **adaptive selection**,
not a fourth candidate preselected before the original confirmation. Candidate
source and all model rules remained frozen; no per-case tuning was added.

For cases 103 and 108, this replaces 13 and 15 room-area products respectively
with exact allowed `(width, length, area)` tables, leaving seven other products.
The room dimensions, permitted shapes, area bands, optional zero state and
fallback for larger domains are unchanged. Variable/constraint counts happen
to remain the same, while the native constraint types and memory use change.

| Case / seed | Control penalty | Area penalty | Control target time (s) | Area target time (s) | Control → area RSS (MiB) |
| --- | --- | --- | --- | --- | --- |
| 103 / 73 | 67.98 | 83.510 | 27.54 | Miss | 243 → 322 |
| 103 / 101 | 98.61 | 54.690 | 29.51 | 16.75 | 243 → 321 |
| 108 / 73 | 504.61 | 146.500 | 22.25 | 29.25 | 255 → 340 |
| 108 / 101 | 108.30 | 91.000 | 27.39 | 26.59 | 254 → 341 |
| average / 73 | 21.95 | 25.990 | 17.94 | Miss | 195 → 223 |
| no_veranda / 73 | 66.15 | 64.520 | 27.50 | 24.17 | 240 → 260 |

The final comparable result is **4/6 better and 2/6 worse**
on the same six single-worker case/seed pairs. Early four-for-four development
and screening success must not be reported as a universal result. Higher memory
is a real implementation tradeoff, not a quality-rule relaxation. See
`additional_design.json` and `area_followup_design.json` for the selection and
stop rules. No further performance search was conducted after these declared
follow-ups.

## Quality preservation and limits

The evidence has two layers:

1. **Model semantics:** algebraic arguments, independent arithmetic, finite-domain counterexample searches, and original-versus-candidate pinned-layout optimization support retention of hard feasibility and the original score. Optional absence, negative predicates, integer rounding, repeated rules, identity and assumptions are explicitly considered.
2. **What a timed search returns:** compare objective components and direct geometry as well as totals. Equal model semantics do not imply identical sampled layouts, equal values of every preference, or unchanged diversity frequencies.

The development quality review found no overlaps/outside-floor geometry and retained the 80% coverage gate in every solved layout it inspected. It also found lower total penalties accompanied by worse individual components. For example, improved bounding-envelope dead-space can coexist with lower utilization of the full allowed floor because the envelope shrinks.

**Existing policy mismatch:** these saved solver profiles forbid only a bathroom's *full* front exposure (`not_full_wall`), while the current independent exposure evaluator forbids *any* front-visible segment. Examples in the earlier development snapshot exposed 0.3 m, 1.2 m or 0.4 m of bathroom front wall where matched controls exposed none. The candidate did not weaken the rule; different search results exposed the existing gap. This prevents claiming universal architectural quality from solver feasibility/total alone. No policy was changed during this optimization.

Those observations concern initial rectangles only. Later refinement and wall expansion may change geometry and visibility; no final-plan claim follows without measuring that stage. Opening-dependent circulation/privacy evaluation is deliberately not used to judge a plan before openings exist.

## Verification and methodology

- Matched comparisons use the same runtime-compiled MA1 input, hard settings, objective weights, seed, workers, coordinate scale and time limit.
- Native solve logs and incumbent callbacks are enabled equally. Measurements are instrumented and exclude UI, persistence, openings and final scoring.
- Original-model checking fixes every room's `present,x,y,width,length`, including inactive hallway candidates, and compares optimal scores on that frozen geometry.
- Local equivalence tests cover positive/negative exposure, multi-room counts, optional absence, diagnostic disablement, projected overlap, contacts, ceiling boundaries, wall-group choices, route-disk boundaries and structural area relations.
- Independent cross-reviews found and guarded a genuine zero-minimum-dimension edge in unguarded shared-wall reductions. The installed candidates preserve original behavior by falling back on that unusual domain.
- Result analysis includes process-error ledgers, not only successful `result.json` files. Checker exit status and expected IDs/counts are required; an old cached `passed=true` is insufficient.
- Frozen candidate hashes and fresh confirmation IDs prevent stale results from being reused after code changes. Do not compose two mode tokens from the same installer unless that composition is explicitly supported.

Full proofs, test counts, results and limits are in the individual audit documents. This overview does not convert bounded tests into a universal proof or a broad performance claim.

## Completed evidence and repository checks

- **91 native benchmark attempts across 16 candidate formulations/combinations**;
  statuses: FEASIBLE=90, UNKNOWN=1.
  Total measured native wall time: 42.18 minutes,
  within the declared 60-minute native measurement budget. Correctness checks
  are separate from those timing measurements.
- **All 90 solved layouts** were pinned in the original and candidate
  models: original feasibility, every optimized penalty component and the total
  match. Rebuilt candidate model hashes match the timed models. Fresh
  confirmation/transfer checks also require the frozen candidate source hashes.
- **144 existing regression tests passed for each of four candidates**
  (projections, contacts, route/ceilings and area tables): 576 passing
  test executions, with no failures, errors or skips. These are 144 distinct
  selected tests, not 576 different tests.
- Independent geometry checks found no overlap, out-of-floor room or coverage
  violation in the 90 solved initial/refinement layouts.
  9 layouts nevertheless have some bathroom front visibility under
  the existing weaker solver policy described above. This is not a full
  architectural-quality or diversity certification.
- `source_integrity.json` confirms all 537 materialized pre-existing Git files
  are unchanged. Two user-owned personal HTML files were not materialized;
  they are retained in the Git base tree and are not deletions.
- `python tools/generate_public_api_manifest.py --check` passes. The unchanged
  documentation checker rejects non-README Markdown in this explicitly
  requested MA1 docs location; the placement issue is recorded rather than
  changing the checker or writing outside the boundary. `repository_checks.json`
  records checks against the selected delivery, excluding local runtime/deps.

The actual host is Linux/Python 3.12.16 with OR-Tools 9.15.6755 on an AMD EPYC
9V45. Timed processes were restricted to logical CPUs 0–1; independent
correctness checks used CPU 2. No 2 GB memory limit was imposed. See
`environment_snapshot.json`. Windows harness execution and the package's
minimum declared OR-Tools 9.10 version were not tested.

Two early exploratory timings are excluded from acceptance comparisons because
of possible brief process overlap; the full records and reasons remain in
`measurement_notes.json`. Development modules gained independent modes during
screening; complete rebuilt model hashes verify the timed models, and fresh
confirmation uses the final frozen file hashes. No successful-only average is
used to conceal misses.

## Integration boundary

This folder stays disposable. No default replacement is selected on the single-worker evidence. Any eventual accepted implementation belongs in its owning Core solver helper, with typed per-model caches or explicit helper arguments. Production must not import this folder, use its global monkeypatches, or dispatch on a particular time budget/worker count.

A production patch should preserve public inputs/results and the existing Lab→Core dependency direction. Share only exact geometric definitions across consumers; keep each policy requirement and assumption guard at its original owner. Cache keys must include the expressions, bounds and model identity they depend on. One-way adjacency witnesses and exact negative/contact predicates must remain distinct.

Retain required fallbacks and their premise checks, especially zero/minimum dimensions, positive denominator bounds, optional geometry, and exceptionally large coordinate scales. Avoid folding configurable hard policies into unconditional structural tables or preparation domains.

A promotion requires one focused change with original-model equivalence and relevant package/MA1 regression checks. Shared helpers used in refinement need unchanged-seed refinement verification before claiming refinement benefit. Document any remaining architectural-policy mismatch separately; do not fix it inside a supposedly equivalent optimization.

The two-vCPU/2 GB Ubuntu target remains a separate resource acceptance check. Worker count is not a CPU quota; process peak RSS excludes the operating system, application services and an RL learner. Tables and caches also need a sustained-process memory policy. No VM certification is claimed by this host benchmark.

## Reproduction and local-agent handoff

The Git branch contains the audit, aggregate timing/score results, prototypes, and test scripts. Full input/configuration snapshots, detailed geometry records and the raw run archive are supplied in the accompanying downloadable bundle. Automatic approval review blocked adding those configuration payloads to GitHub without explicit publication authorization. Extract the complete bundle into the MA1 docs directory before reproducing measurements. `publication_manifest.json` lists the published subset.

[portability_notes.md](portability_notes.md) contains complete Windows and Linux reproduction commands. Use the full [reproduce_manifest.json](reproduce_manifest.json), which runs all six controls and 18 candidates locally; comparing a local candidate against an archived cloud control is not a matched benchmark. Keep archived results separate from freshly measured local results.

[HANDOFF.md](HANDOFF.md) provides the concise local-agent continuation prompt and preserves the disposable-folder boundary. results_summary.csv gives the numeric index. `evidence.zip` (in the downloadable audit bundle) contains raw run records, solver logs, process ledgers and existing-test logs; the audited candidate implementations, proofs, inputs and verification JSON remain directly accessible beside this README. To inspect archived run paths, extract the ZIP into this directory with `python -m zipfile -e evidence.zip .`. Separate those archived runs before making fresh local timing measurements, as explained in the portability notes. `evidence_manifest.json` records every archived file's SHA-256.

## Evidence map

| File | Contents |
| --- | --- |
| [hard_audit.md](hard_audit.md) | All hard registrations, three MA1 overrides and structural invariants; candidate proofs. |
| [soft_audit.md](soft_audit.md) | All soft registrations, exact objective algebra, activity and edge cases. |
| [geometry_audit.md](geometry_audit.md) | Exposure, comparison, projection/contact and packing-capacity semantics. |
| [contact_audit.md](contact_audit.md) | Cross-consumer hallway/shared-wall contact reuse and tests. |
| [quality_interpretation.md](quality_interpretation.md) | Development component tradeoffs, common-target timing, direct geometry and policy gap. |
| [crossreview_benchmark.md](crossreview_benchmark.md) | Independent measurement/oracle review and reproducibility safeguards. |
| [crossreview_geometry.md](crossreview_geometry.md) | Independent review of exposure/caching/projection/capacity equivalence. |
| [crossreview_objectives.md](crossreview_objectives.md) | Independent objective/route proof review and guarded degenerate-domain counterexample. |
| `benchmark.py`, `run_batch.py`, `verify_layouts.py` | Reproducible model construction, serial execution, failure ledgers and original-model validation. |
| `*_candidates.py` | Isolated formulation prototypes; not production imports. |
| `*_test.py`, `*_equivalence.py`, `hard_verify.py` and result JSON | Bounded correctness evidence. |
| `inputs/`, `runs/`, `*manifest.json`, `*.ledger.jsonl` | Frozen requests, per-run results/logs, declared comparisons and attempted-process records. |
