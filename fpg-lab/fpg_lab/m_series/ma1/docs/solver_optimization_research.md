# MA1 solver optimization: independent research

**Purpose:** give the local coding agent useful evidence and application knowledge before its own optimization investigation. This is optional background, not a prescribed search space or implementation plan. The agent should challenge these findings when its code, configuration or measurements differ.

**Reviewed source:** `Mithila001/fpg-core`, `feature-a`, commit `5a1890bdb8a90d78ca018c943446d693ea932246` (the skill-installation commit). **Review date:** 2026-12-15. Production code, profiles and saved runs were not changed. Source inspection was supplemented by bounded, isolated runtime probes and existing contract tests. No optimization has been promoted or demonstrated to be a generally better replacement.

Companion files: [coding-agent prompt](solver_optimization_prompt.md), [evidence and reproduction notes](solver_optimization_evidence/README.md), [recorded probe results](solver_optimization_evidence/results.json), and [probe source](solver_optimization_evidence/probe_ma1.py).

## 1. Findings that change how the problem should be understood

| Finding | Evidence | What it establishes |
| --- | --- | --- |
| The committed initial budget is 5 seconds, refinement A is 2 seconds per round, and openings have a separate 10-second budget. | Effective configuration and active orchestration. | The user's observed 60–120 seconds cannot be attributed to the checked-in initial limit alone. Actual saved run inputs remain necessary. |
| MA1 replaces three Core constraints and compiles its own configuration. | Active imports, registry and runtime. | Calling generic Core defaults is not an equivalent MA1 benchmark. |
| Initial hint input is currently disabled by MA1. | `flow.effective_profiles` and initial request construction. | Shared normal/hint-guided generation is the desired future contract, not an existing MA1 input mode. |
| Refinement means another CP-SAT solve; geometric post-processing follows separately. | Active loop, seed policy and profile. | Each stage has a distinct cost, objective and effect on geometry. |
| Model construction took about 27–35 ms in the sampled cases; native solves consumed their 5- or 30-second budgets. | Seven instrumented initial solves. | Python construction was a small part of these calls. This does not identify which model formulation makes search difficult. |
| Feasible geometry did not always lead to an evaluable final plan. | One downstream opening solve was infeasible. | Solver success and final-plan success are different outcomes. |
| Peak process RSS was approximately 192–262 MiB in these probes. | Linux process high-water marks, one/two solver workers. | Small examples are encouraging for a constrained machine; this is not certification of a 2 GB Ubuntu deployment or an RL workload. |
| Concrete redundant model construction exists. | Source inspection, model-construction counts and presolve logs. | There are testable opportunities, but no measured optimization speedup follows merely from finding redundancy. |

The source facts above are detailed in sections 3–6 and sources [C1], [C2], [C3], [C4]. The complete measurements, including unsuccessful attempts, are retained in the evidence file.

## 2. Application requirements supplied by the owner

The intended outcome is the maximum practical reduction in generation and solver-refinement computation while preserving architectural quality, meaningful diversity and intended behavior. No numerical speedup target was imposed.

Normal generation should operate without hint-point locations. Future RL-assisted generation should supply locations to the **same solver pipeline**, with the learner aiming to improve efficiency and possibly final quality. RL implementation is outside this investigation. The ordinary solver must not be weakened on the assumption that a future learner will compensate.

Inputs will vary in floor boundary and room requirements. The initial learning workload will use medium-sized layouts and a small family of common room templates, likely fewer than ten, with configured room size ranges held fixed. This context does not authorize specialization to a single template or dropping supported cases.

The future resource target is approximately two vCPUs and 2 GB RAM on Ubuntu. Current reported desktop performance is one to two minutes per generation on a Ryzen 5600G. Neither the actual slow run snapshot nor the proposed VM was available here. The current MA1 evaluator is usable but still developing and must not be the sole quality oracle.

The owner permits architectural alternatives and isolated experiments, including substantial internal redesign, provided chain reactions are understood. The local optimization agent may create one disposable subdirectory under `fpg-lab/fpg_lab/m_series/ma1/` and modify only that directory. Existing source, profiles, runs and tool configuration remain read-only. This report and its evidence were separately authorized at the requested MA1 documentation location.

## 3. The active execution path

### Effective configuration matters

`Runtime.validate_profile` compiles MA1's room-sizing document, checks stage consistency, decodes its opening policy, and derives the veranda–living shared-wall requirement from entrance dimensions. `flow.prepare` resolves the profile, seed, hallway selection, requirements and preprocessed specification into a saved input snapshot. `flow.execute` reconstructs the effective configuration from that snapshot. Reading a generic Core profile or the raw JSON alone misses these transformations. [C1] [C2]

`ma1.constraints.build_registry()` replaces Core's `room_relations`, `hallway_connectivity` and `aspect_ratio` implementations. These local policies include kitchen/dining access and special room behavior. The local module already imports Core solver internals; this is an existing change-impact boundary for later refactors. [C3]

### Stage behavior and failure handling

```mermaid
flowchart TD
    R["Requirements and saved profile"] --> P["Compile and preprocess"]
    P --> I["Initial CP-SAT attempt"]
    I -->|"Solved"| F["Zero to five refinement A solves"]
    I -->|"Unknown and retries remain"| I
    I -->|"Infeasible, invalid, or exhausted"| X["Failed generation"]
    F --> G["Geometric post-processing"]
    G --> O["Opening generation"]
    O -->|"Solved"| E["Architectural evaluation"]
    O -->|"Failed"| K["Geometry retained; evaluation unavailable"]
```

Each refinement receives the latest successful plan. An unsuccessful refinement retains the previous plan. The loop repeats **refinement A**; refinement B is configured and validated but not selected by this loop. Initial retries increment the random seed and stop on proven infeasibility or an invalid model. Progress persistence occurs throughout. [C1]

An outer `completed` run does not guarantee successful openings or a passing evaluation. Opening failure preserves geometry, and evaluation failure or invalidity does not automatically turn the case into a failed run. These outcomes must not silently disappear from performance comparisons. Infeasibility analysis is a separate explicitly requested operation, not an automatic extra solve on every run. [C1] [C12]

### Relevant committed defaults

| Setting | Initial | Active refinement A | Openings |
| --- | --- | --- | --- |
| Search limit | 5 s | 2 s per round | 10 s |
| Solver workers | 0, automatic | 0, automatic | 1 |
| Geometry coordinate scale | 1 | 1 | Separate opening scale: 10 |
| Seed source | Forced to none by MA1 | Previous floor plan | Separate placement model |
| Position/size tolerance | None | 20 / 10 project units | Not applicable |

These are committed defaults, not a claim about the owner's saved settings. Initial time overrides, retry counts, selected refinement rounds and persisted profiles can materially change a real run. A single-worker MA1 job executor serializes application jobs; it does not restrict CP-SAT to one worker. [C1] [C2] [C4]

With ten project units per metre, geometry scale 1 represents 0.1 m coordinate increments. Core's generic scale default is different. Changing coordinate resolution is a mathematical behavior change, not a neutral implementation detail. [C5]

## 4. What was measured

### Method and limits

The isolated environment used Python 3.12.16, OR-Tools 9.15.6755, Shapely 2.2.0, Optuna 5.1.0, Pydantic 2.14.4 and NiceGUI 3.17.1. The package allows OR-Tools `>=9.10`; the owner's installed version is unknown.

Every probe ran in a fresh process restricted to two logical CPU affinity slots. This is **not** an emulation of the proposed cloud VM's CPU performance, scheduling or memory. No 2 GB memory limit was enforced. Dependencies and generated data were isolated under the research workspace.

The probe used real MA1 profile compilation, preprocessing, effective profiles and the custom registry, then called the unchanged model builders and solver with explicitly recorded worker/time overrides. It added model-construction observations, search logging and incumbent callbacks. These add instrumentation overhead. It did not run the GUI server, `flow.execute`, normal result persistence, retries or an RL learner. NiceGUI was nevertheless imported by the existing MA1 package. Two probes additionally ran the existing downstream computational APIs.

The checked-in Average preset produced 10 rooms including two hallways, on an effective 98 × 131 floor. Full produced 12 rooms including two hallways, on 100 × 148. Both requests specify maximum limits of 220 × 165; preprocessing selects the actual floor. Thus raw request limits must not be confused with solver dimensions. [C6]

### Initial-solve observations

Objective values below use the project's existing solver scale; lower is better for that fixed objective. They are **not** final evaluator scores.

| Preset | Seed | Workers | Budget | Status | First feasible | Final objective | Peak process RSS |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Average | 19 | 1 | 5 s | FEASIBLE | 1.417 s | 149.27 | 192.8 MiB |
| Average | 19 | 2 | 5 s | FEASIBLE | 2.780 s | 88.00 | 222.6 MiB |
| Full | 19 | 1 | 5 s | UNKNOWN | None | None | 212.0 MiB |
| Full | 19 | 2 | 5 s | FEASIBLE | 3.631 s | 113.13 | 245.8 MiB |
| Full | 19 | 2 | 30 s | FEASIBLE | 3.943 s | 77.76 | 261.9 MiB |
| Average | 42 | 1 | 5 s | FEASIBLE | 2.325 s | 146.94 | 191.7 MiB |
| Full | 42 | 2 | 5 s | UNKNOWN | None | None | 236.2 MiB |

There were seven initial calls, five with feasible geometry and two `UNKNOWN` outcomes. This small, deliberately varied sample is not an estimate of the application's feasibility rate, a worker ranking, a diversity evaluation or a controlled optimization A/B result. In particular, Full with two workers succeeded at seed 19 but not seed 42. Average's first feasible result arrived sooner with one worker, whereas its final objective was better with two.

All initial calls consumed approximately their search budgets. A better search trajectory therefore need not shorten wall-clock time while the optimizer continues using its allotted budget. Faster first feasibility and better quality at a fixed budget are different improvements; neither alone proves a faster completed acceptable plan.

### Downstream observations

- **Average, seed 19, two workers, 5 s:** geometric post-processing succeeded in about 0.008 s. Openings returned `INFEASIBLE` in about 0.022 s overall. Diagnostics reported no valid garage door candidate/route. No final architectural evaluation was available. This is evidence that feasible geometry cannot be counted automatically as a usable final result, not a diagnosis of the general opening failure rate.
- **Full, seed 19, two workers, 30 s:** one refinement-A call returned feasible in approximately 2.003 s; post-processing took approximately 0.023 s; openings returned feasible after approximately 10.026 s; evaluation took approximately 0.011 s and reported critical gates passed with score 93.9753. That score belongs to the plan **after all those stages**, not directly to the initial objective 77.76. It remains subject to the owner's evaluator caveat.

Peak RSS is a whole-process high-water mark, including imports, runtime objects, model/search memory and any downstream processing/serialization. It is not per-stage memory, total VM usage, disk requirements or RL headroom. These small measurements support further testing on a small VM; they do not establish long-run stability or largest-supported-input memory.

### Model construction evidence

| Model | Variables before presolve | Constraints before presolve | Instrumented Python model build |
| --- | ---: | ---: | ---: |
| Average, 10 rooms | 3,718 | 6,936 | 26.9–29.0 ms |
| Full, 12 rooms | 5,406 | 10,210 | 34.1–35.3 ms |

The complete MA1 preparation call took roughly 0.16–0.19 s in representative probes; Core integer preparation and extraction individually took fractions of a millisecond. These observations do not measure UI/persistence overhead or establish behavior on larger cases.

Per-rule construction tracing found the following marginal additions in the current construction order:

| Rule | Average: variables / constraints | Full: variables / constraints |
| --- | ---: | ---: |
| Hard exterior exposure | 1,819 / 3,645 | 2,868 / 5,744 |
| Soft fully shared wall | 957 / 1,493 | 1,347 / 2,091 |
| Soft hallway efficiency | 297 / 441 | 361 / 537 |
| Cluster-position preference with both multipliers zero | 34 / 64 | 40 / 76 |

These are **construction counts, not shares of search time**. Cached helpers are charged to their first consumer, so attribution is order-dependent. Removing a whole rule would change the problem and would not establish an acceptable optimization.

Presolve is already simplifying substantially. The recorded Average one-worker log reduced variables from 3,718 to 3,111 and reported 729 applications of its duplicate-constraint removal rule. The Full 30-second log reduced variables from 5,406 to 4,428 and reported 1,099 such applications. Search began at roughly 0.45 and 0.74 seconds respectively. These are observations from those logs, not estimates of savings available to a rewrite.

## 5. Source-backed opportunities and their limits

The following are independent findings, **not a required optimization checklist or a ranking of bottlenecks**. All performance benefits remain hypotheses unless separately measured. Native presolve may already remove redundant structure, and a smaller model can search worse.

### Confirmed redundant construction

**Duplicate hallway overlap caps.** `h_hallway_parallel_overlap.py` adds the same horizontal inequality twice and the same vertical inequality twice for each unordered hallway pair. This introduces `H × (H − 1)` duplicate rows for H hallway candidates. The local scale is small; removing them is not evidence of a large performance gain. [C7]

**Repeated non-hallway spans.** `h_hallway_dimensions.py` reconstructs the same non-hallway X and Y spans inside each hallway iteration. Reusing each span within that invocation could avoid `6 × (H − 1)` helper variables and defining constraints. Cache identity must retain the eligible room set and axis. [C8]

**A disabled cluster objective still constructs helpers.** MA1's outer `floor_cluster_position` weight is nonzero, but both internal multipliers are zero. The rule constructs presence/bounding-box helpers before returning zero. The probe confirmed the additions shown above. A short circuit would need to preserve input validation. Outer weight-zero constraints are already skipped by the builder. [C9]

### Repeated exact geometry

Shared-wall coverage, bathroom/hallway walls, hallway shared walls, hallway efficiency and parallel overlap independently construct projected overlaps and face contacts. `ModelContext` currently caches adjacency and exposure, but not all exact projected geometry. Reuse within a model may reduce construction and presolve work. Reusing variables across different models is invalid, and helpers with different presence/direction/reification semantics cannot be treated as identical. No cache implementation or speedup was tested here. [C5] [C7] [C8] [C10]

### Formulation complexity

**Exposure.** A continuous-segment exposure request considers the room edge and other rooms' projected endpoints as possible segment starts, checking blockers for each. This is quadratic in room count per room/side request and can become cubic across a growing family of room requests. Full-wall mode is structurally simpler. Existing caches reuse identical queries and blocker definitions. Any alternative must preserve outward visibility through recesses and open space, continuous exposure and negative exposure rules; boundary contact or summed fragments are different semantics. [C11]

**Normalized soft preferences.** Dead-space, shared-wall and hallway-efficiency penalties use integer ceiling division, sometimes with decision-dependent denominators. They combine products, extrema and normalized ratios. Replacing ratios with absolute deficits, fixed denominators or coarse penalty resolution can change layout ordering. An equivalent reformulation is a research possibility; changing the objective is a separate tradeoff. [C10] [C13]

**Kitchen/dining route geometry.** MA1 constructs contact-coordinate and squared-distance helpers for kitchen/dining/hallway alternatives. Some defining equations remain unconditional even when the route witness is not chosen. Their importance to runtime is unmeasured. Replacing Euclidean distance with Manhattan distance, or reducing access to generic connectivity, changes behavior. [C3]

**Dimension domains.** Prepared room maximum X/Y spans initially use the floor dimensions, with area and short-side restrictions enforced separately. Existing bounds may support tighter explicit integer domains. Optional absent hallways must retain zero geometry, and directed rounding must stay correct. CP-SAT may already infer much of the tightening; source inspection does not establish a benefit. [C5]

## 6. Semantic traps relevant to any redesign

**Witnesses and exact truth values differ.** Ordinary adjacency literals are one-way witnesses: true enforces contact, but false need not prove no contact. Attached-bathroom pairing uses full reification because it must prohibit additional geometric pairings. Negative exposure also needs exact truth semantics. Substituting a cheap witness for an exact predicate can silently weaken rules. [C14]

**Orientation labels are not universal.** The hallway-dimension rule's horizontal choice identifies the corridor width axis. The parallel-overlap rule uses `width >= length`. Those are not necessarily the same fact for near-square hallways. Sharing the variable merely because both are named horizontal can change the model. [C7] [C8]

**Optional presence and identity matter.** Solver-selectable inventory currently makes hallway candidates optional. Their intervals and zero-geometry behavior are structural. Bedrooms of the same type can still differ by IDs, relationships, attached bathrooms or future hints; geometric mirrors can differ under front-facing policies. A symmetry reduction needs true interchangeability, not just matching type labels. Preserving theoretical feasibility does not prove preserved diversity under a time limit. [C5] [C14]

**Diagnostic guards have ownership.** `ModelContext.require` applies policy assumptions during infeasibility analysis; defining geometry remains unconditional. Shared helpers must not inherit a policy guard accidentally. Moving policy restrictions into unconditional variable domains may preserve ordinary solves yet change conflict attribution. Normal generation does not invoke this analysis automatically. [C12]

**Core must remain independently usable.** The public solver already accepts typed requests and an optional registry without server/UI dependencies. Each call constructs a new model and a new solver; reusing the service object does not reuse learned search state. MA1 package import currently imports NiceGUI eagerly, so “no browser/server running” and “no UI dependency imported” are different claims. [C2] [C5]

## 7. Hints and refinement: what is known versus still open

Core provides three independent mechanisms:

1. Search hints suggest X/Y and optionally width/length values.
2. Non-null position/size tolerances add hard bounds around seed geometry, even when hint application is disabled.
3. A seed-stability soft term adds a preference for staying near the seed.

Center-only hint points are converted into suggested origins using estimated room dimensions. Exact center proximity is handled separately by bounds or stability terms. A performance comparison must not silently turn guidance into additional restrictions. [C5] [C15]

Initial and refinement objectives are also different: MA1's initial bathroom-depth weight is 2, refinement A's is 3, and refinement adds seed stability. Between refinement rounds the reference plan changes. A lower or higher raw objective across stages is therefore not a common architectural-quality trend. Per-round movement bounds are relative to the previous successful plan and do not define an overall bound from the original hint. [C1] [C4]

Geometric post-processing may then expand rooms and merge hallway components. Hallway merging retains source identities through redirects, so initial/final comparisons should respect those mappings. [C16]

OR-Tools itself does not promise to follow hints, return nearby geometry, or run faster because hints were supplied. [O1] Consequently, large refinement movement alone does not establish a problem for future RL. The unanswered question is whether changing a hint reliably improves generation cost or final quality. Many-to-one processing may erase some differences; predictable refinement may preserve useful influence. No RL experiment or action-sensitivity study was performed here, and there is no evidence-based reason in this review to disable refinement or deliberately lower quality.

## 8. Other runtime context the agent should not confuse with solving

### Timing boundaries

| Metric | Current coverage |
| --- | --- |
| Core execution duration | Validation, preparation, model construction, native solve and extraction. |
| Solver `WallTime` | Native solve invocation, excluding preceding Python model construction. |
| MA1 initial attempt duration | Core call; captured before result serialization. |
| MA1 refinement/post-process/opening stage duration | Action plus result-document conversion; surrounding saves excluded. |
| MA1 case duration | Includes interim saves, but excludes pre-queue preparation, setup before its timer and final persistence. |

The stage-timing asymmetry follows Python's evaluation order in `record`: result-document conversion occurs before the duration expression. Subtracting these fields as if they had identical boundaries can misattribute work. [C1] [C5]

### Storage and DEBUG behavior

Every `Store.update_run` rereads/decompresses the complete run, merges changes and rewrites it. Writing recursively converts values, constructs indented JSON and UTF-8 bytes, compresses, and flushes with `fsync`. The flow has already converted its cases before that second conversion. Growing histories can therefore incur repeated CPU, allocation and I/O costs. Their contribution to the owner's latency is unmeasured here. [C17]

Solver DEBUG mainly collects final counters; it does not install the probe's solution callbacks. Geometric post-processing DEBUG can retain much larger candidate/rejection geometries and inspection data. Its pipeline also copies geometry for ownership and rollback. Those copies protect behavior and cannot simply be removed without understanding mutation. [C16] [C17]

Wall extension already has bounded iterations/candidate budgets and caches for unchanged failed targets and wall contacts. Generic advice to add limits or caching should account for what exists. Its safeguards are post-processing-owned; the owner's earlier removal of inherited solver constraints should not be reversed by accident. [C16]

## 9. External mechanisms checked against primary sources

- **Workers:** OR-Tools uses a search portfolio; worker count can change the search strategies as well as parallelism. There is no linear-speedup guarantee. Its parameter source explicitly recommends multiple seeds for robust comparisons. [O2]
- **Termination/status:** gap-based stopping can return `OPTIMAL` with a nonzero remaining objective gap. Objective/bound values and acceptance conditions matter alongside status. The solve budget begins at `Solve`, not at preprocessing. [O2]
- **Memory:** `max_memory_in_mb` is documented for the pure SAT solver, with CP-SAT generalization outstanding in v9.15. It is not a reliable 2 GB application cap. Native RSS and OS/other-process headroom require separate assessment. [O2]
- **Python/native distinction:** the binding releases the GIL during native solving. Python profiling can reveal time spent at that boundary but cannot explain all native search costs. Callbacks and profilers add overhead. Python allocation tracing alone does not account for all extension-library memory. [O3] [O4] [O5]

These mechanisms were checked against v9.15, matching the probe runtime. They should be rechecked if the actual local OR-Tools version differs. They establish interpretation, not a specific MA1 optimization result.

## 10. Verification, limitations and handoff

**Executed:** 137 existing tests passed in 2.45 seconds across center hints, exact exposure, shared walls, optional hallways, infeasibility analysis, MA1 flow, special shapes and optional inventory. They substantiate relevant contracts; mocked orchestration tests are not performance evidence. Exact test selection and command are in the [evidence notes](solver_optimization_evidence/README.md).

**Not established:** the largest bottleneck in the owner's actual configuration; a quality-preserving speedup; a preferred worker count; diversity preservation; broad-input success rates; memory behavior over thousands of runs; suitability of the exact VM; or the usefulness of an RL hint policy. No production optimization was applied.

The source observations, measured trajectories and primary references should reduce rediscovery effort. They should not constrain the agent to these examples or substitute for its own baseline and admissibility judgment. A mathematically equivalent model may still change time-limited search outcomes; a promising isolated result needs wider evidence before becoming a default.

Both installed skills were verified at this commit: `benchmark-optimization-loop` and `python-performance-optimization`. Their guidance supports measurement but does not expand the owner's write permissions or authorize promotion into production. Serena was **not available in this ChatGPT tool session**; the local agent has the owner's existing connection. Serena's project workflow can create configuration or memories, so use of that connection must respect the disposable workspace boundary. [O6]

The public API manifest check passed. The baseline documentation check passed; with these deliverables it reports only two placement violations, for this report and the prompt. Its allowed roots do not include the explicitly requested MA1-local docs directory. Local links are valid. The requested destination was retained, and no checker or production file was changed to relax that policy. The full receipts are in the companion evidence notes.

## Source index

All project links are pinned to the reviewed commit. They substantiate current behavior, not future design intent. Statements about measured results refer to the accompanying probe evidence; interpretations are identified separately in the text.

| ID | Source and relevant symbols |
| --- | --- |
| C1 | [MA1 flow][C1]: `effective_profiles`, `prepare`, `execute`, `record`, `active_specification`. |
| C2 | [MA1 runtime][C2]: `Runtime.validate_profile`, execution ownership; [MA1 package import][C2b]. |
| C3 | [MA1 constraints][C3]: custom `build_registry`, room relations and route helpers. |
| C4 | [MA1 configuration][C4]: initial/refinement/opening defaults; [refinement selector][C4b]. |
| C5 | [Core solver API][C5], [model][C5b], [preparation][C5c], [runner][C5d], [builder][C5e]. |
| C6 | [MA1 preprocessing][C6] and [Core floor selection][C6b]. |
| C7 | [Hallway parallel overlap][C7], especially repeated cap rows and orientation definitions. |
| C8 | [Hallway dimensions][C8], `_room_span` and per-hallway construction. |
| C9 | [Cluster position][C9], `build_penalty`. |
| C10 | [Fully shared wall][C10], [hallway efficiency][C10b], [bathroom wall][C10c], [hallway wall][C10d]. |
| C11 | [Exposure encoding][C11] and [rule adapter][C11b]. |
| C12 | [Core infeasibility analysis][C12] and [MA1 diagnostic invocation][C12b]. |
| C13 | [Penalty arithmetic][C13] and [dead-space objective][C13b]. |
| C14 | [Adjacency witnesses][C14] and [exact attached-bathroom pairing][C14b]. |
| C15 | [Seed stability][C15]; seed preparation/application also in C5. |
| C16 | [Post-process pipeline][C16], [wall extension][C16b], [hallway merge][C16c], [protection][C16d]. |
| C17 | [MA1 persistence][C17], [serialization][C17b], [Core adapter][C17c]. |

[C1]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/flow.py
[C2]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/runtime.py
[C2b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/__init__.py
[C3]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/constraints.py
[C4]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/configuration.default.json
[C4b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/integrations/fpg_core/solver.py
[C5]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/api.py
[C5b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/model.py
[C5c]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/preparation.py
[C5d]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/runner.py
[C5e]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/builder.py
[C6]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/preprocessing.py
[C6b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_preprocessing/preparation.py
[C7]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/h_hallway_parallel_overlap.py
[C8]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/h_hallway_dimensions.py
[C9]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/s_floor_cluster_position.py
[C10]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/h_fully_shared_wall.py
[C10b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/s_hallway_efficiency.py
[C10c]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/h_bathroom_hallway_shared_wall.py
[C10d]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/h_hallway_shared_wall.py
[C11]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/exposure.py
[C11b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/exposure_rules.py
[C12]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/diagnostics.py
[C12b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/diagnostics.py
[C13]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/base.py
[C13b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/s_dead_space.py
[C14]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/geometry.py
[C14b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/room_specific/h_attached_bathroom_pairing.py
[C15]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_solver/constraints/s_seed_stability.py
[C16]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_post_processing/pipeline.py
[C16b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_post_processing/processors/wall_extension.py
[C16c]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_post_processing/processors/hallway_merge.py
[C16d]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/src/fpg_core/floor_plan_post_processing/protection.py
[C17]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/m_series/ma1/storage.py
[C17b]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/core/serialization.py
[C17c]: https://github.com/Mithila001/fpg-core/blob/5a1890bdb8a90d78ca018c943446d693ea932246/fpg-lab/fpg_lab/integrations/fpg_core/adapter.py
[O1]: https://github.com/google/or-tools/blob/v9.15/ortools/sat/cp_model.proto#L652-L667
[O2]: https://github.com/google/or-tools/blob/v9.15/ortools/sat/sat_parameters.proto
[O3]: https://github.com/google/or-tools/blob/v9.15/ortools/sat/python/cp_model_helper.cc#L1280-L1306
[O4]: https://docs.python.org/3.12/library/profile.html
[O5]: https://docs.python.org/3.12/c-api/memory.html
[O6]: https://oraios.github.io/serena/02-usage/040_workflow.html
