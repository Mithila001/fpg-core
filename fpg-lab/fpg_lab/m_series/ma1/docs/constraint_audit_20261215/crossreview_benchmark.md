# Independent benchmark-method review

Reviewed `benchmark.py`, `run_batch.py`, `verify_layouts.py`, the three initial manifests, ten completed solve records, and eight completed pinned-layout checks. This review did not run timing solves. It concerns method correctness, not which formulation wins. Later confirmation runs and any later harness edits need to be read alongside these observations.

## Verdict

**No blocking mismatch found in the completed comparisons inspected.** Within each of the three case/seed/worker/time groups, the snapshot hash, prepared-specification hash, and complete serialized effective profile were identical. The two case shapes retain all 13/15 candidate-room records. All eight pinned comparisons checked both models to OPTIMAL, matched their weighted objective, and also happened to match every recorded raw penalty component. Incumbent-minus-pinned objective was zero apart from floating-point representation at approximately 3e−14.

Final confirmation should use a frozen candidate implementation, fresh output identifiers, serial execution, and the same explicit invariants. Development timing records with possible process overlap must not be used as decisive speedup evidence.

## What the harness gets right

| Concern | Observation |
| --- | --- |
| Active MA1 path | Uses current `Runtime.validate_profile`, `flow.effective_profiles`, prepared specification, and the MA1 registry. It does not accidentally benchmark generic Core rules. |
| Matched policies | The exact same supplied snapshot goes through the same compilation path for control and variant. Candidate installation occurs after request preparation and changes construction only. Budgets, worker count, seed, scale, hard settings, weights, and hint policy are explicit. |
| Initial versus refinement | Initial remains hint-free. Refinement can receive a fixed preceding plan; `active_specification` removes only inactive hallway candidates when the refinement profile has no selection range. An actual refinement comparison must reference the same preceding-plan file. |
| Objective scale | Solver objective and bounds are divided by `OBJECTIVE_SCALE=1000`, matching Core's runner. Soft weights are still applied by the original builder as `round(weight×10)`. Raw component penalties are retained separately. No accidental 10×/100× mismatch found. |
| Optional hallway geometry | The extracted public floor plan omits absent halls, but `geometry` records every model room's `present,x,y,width,length`, including absent zero geometry. The checker fixes all five fields on every original model candidate, so it cannot silently add/drop hallways while validating. |
| Frozen model check | Builds a fresh unmodified model and candidate model, pins exactly the same room geometry, and requires OPTIMAL in both with matching best objective. This is stronger than only checking that the candidate returned FEASIBLE. |
| Auxiliary choices | Allows an incumbent to have a worse auxiliary assignment than the optimal assignment for its fixed geometry; rejects the impossible direction where a reported candidate beats the original model's best score for that geometry. This is appropriate for one-way witnesses and solver incumbents. |
| Failed solves | UNKNOWN/INFEASIBLE/MODEL_INVALID produce explicit result records with no fabricated objective. The observed UNKNOWN candidate remains recorded. |
| Process errors | Batch captures exit code, stderr, stdout, complete command, and process wall time, writes the ledger, then stops on a process error. Failed executions must be included from the ledger in analysis, since they may have no result.json. |
| Time scope | Separately measures preparation, construction, native solve, and extraction. `total_core_seconds` deliberately excludes imports, input compilation, UI, persistence, openings and scoring. Do not describe it as complete workflow latency. |
| CPU and memory | Process CPU time includes native solver threads; Linux `ru_maxrss/1024` is a process-lifetime peak in MiB. Affinity and lack of an enforced memory cap are recorded. A successful run does not establish a 2 GB Ubuntu deployment budget. |
| Patch lifetime | Hooks are restored after model construction, including exceptions. The model already contains the variant's constraints, so restoring Python functions before `Solve` does not undo the candidate. |

## Reproducibility safeguards needed for final confirmation

1. **Freeze code and validate recorded hashes.** `benchmark.py` records each candidate module SHA-256, but `verify_layouts.py` currently imports whichever module exists at verification time. At review time the first `dev_103_s19_w1_grouped` run's soft-module hash differed from the current file; later changes may be unrelated additions, but the hash alone cannot establish that. Final confirmation should reject mismatched candidate hashes or preserve/version the implementation used in each run. Baseline source and input hashes should likewise be checked before accepting replayed evidence.

2. **Use fresh IDs or verify fingerprints when resuming.** `run_batch.py` skips any existing `result.json` without checking that its command, snapshot or candidate source matches the new manifest. This is safe for an unchanged interrupted batch but not for changing a variant under the same ID. Fresh confirmation IDs avoid stale results; a robust reusable harness should verify fingerprints.

3. **Avoid duplicate module tokens.** `install_variant` accepts arbitrary `module:mode+module:mode`, but `hard_candidates.install()` first restores that module's prior hook. Two hard tokens would therefore silently undo the first one. Current manifests do not contain such duplication. Use explicit combined modes or reject repeated module names.

4. **Join process ledgers with solve results.** Summaries based only on `runs/*/result.json` would miss a Python crash, build exception or killed process. The batch preserves those failures in its ledger, so final totals and failure rates should use that ledger. Unattempted manifest entries after an abort are incomplete work, not successful runs and not attempted solver failures.

5. **A checker exception is an inconclusive check, never a pass.** `verify_layouts.py` persists completed check rows; a failure before constructing that row can leave an older file with `passed=true`. Require successful process exit plus expected verified IDs/count, not only the cached aggregate flag. UNKNOWN or FEASIBLE in the pinned check correctly fails the present gate because equal optimal scores were not established.

6. **Pin-source provenance.** For `--pin-result`, benchmark statistics and `model_sha256` are currently captured before fixed-geometry rows are added. This does not affect the free-layout comparisons inspected. If that mode is used as evidence, also hash the pinned geometry and capture final solved-model metadata. Refinement seed plans should also have recorded content hashes, not just paths.

7. **Original-model equality is sample evidence.** A fixed-layout check confirms retained hard feasibility and objective equivalence for those layouts. It cannot prove that the candidate has not removed other possible layouts. That is why algebraic arguments, finite-domain counterexample checks and optional/negative cases remain necessary. It also does not establish output diversity distribution or architectural quality beyond the current model.

8. **Inspect components, not only their sum.** Current pinned comparisons matched every recorded raw component as well as the weighted sum. Keeping an explicit component comparison is useful: equal totals could theoretically hide compensating scoring changes. Terms with an effective zero objective coefficient or intentionally free auxiliaries need an explained exception rather than a blanket assertion.

## Timing interpretation

Both control and variant force search logging and install incumbent callbacks. These settings are consistent across variants but differ from a normal run whose serialized profile has `log_search_progress=false`. They add instrumentation cost that can vary with solver activity. Findings therefore apply directly to this instrumented experiment; an uninstrumented confirmation of a substantial winner is useful before deployment claims.

A fixed 30-second solve usually returns close to 30 seconds regardless of formulation efficiency. Useful metrics are first feasibility, final common objective, feasibility frequency, CPU, and time to a common quality threshold using recorded incumbents. A quicker first feasible result is not itself equal-quality acceleration. If a baseline incumbent has auxiliary slack, its raw reported objective may overstate how poor its geometry is; compare against its original-model pinned optimum when using that geometry as a quality target. The eight checks inspected did not have meaningful slack.

The first grouped 103/seed19 development solve and initial 108/seed19 control may briefly have overlapped. That can perturb clock-bounded search even with one solver worker, because both processes are restricted to the same two CPUs and can also consume preprocessing/logging CPU. Keep these as exploratory records and obtain serial controls and candidates for confirmation.

No internal harness call introduces concurrent solves. Independently launching multiple batch processes would still create contention; serialize the overall experiment orchestration, not just each individual batch.

## Area-table scope and memory review

The `area_table` candidate preserves structural geometry: its rows enumerate exactly the prepared dimension/area/width-axis relation; it includes zero dimensions only for optional absence; it retains original presence bounds, interval type, coordinates, end equations and `NoOverlap2D`. Configurable aspect ratios, hallway policy, coverage and seed constraints are not folded into unconditional tuples. The 5,000-tuple cap and degenerate-domain fallback use the original product relation, preserving capabilities rather than rejecting larger requests.

A table's compact source representation does not predict native search-memory cost. CP-SAT may expand tuple relations into many literals and clauses during presolve. The current per-process tests and tuple cap bound the experiment but do not certify the target VM. The immutable tuple cache also has a 128-entry bound; a long-lived production process could retain more shape data than these fresh one-case processes. Any promotion must consider native peak memory and sustained-process cache policy, as well as search speed. A result that exceeds the memory budget is not admissible merely because the encoding is mathematically equivalent.

## Recommendation to the parent

Continue the matched experiments. No evidence from this review requires discarding the prepared inputs or existing model-equivalence checks. Use fresh, serial confirmation runs with frozen source; retain all failed attempts; require successful original-model verification of the intended result set; and separate initial-feasibility improvement from equal-quality acceleration and deployment readiness.
