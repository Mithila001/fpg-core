# P02 full floor-plan generation

P02A takes an editable floor-plan request and a selected system configuration. A
template only populates the editor; the submitted request is authoritative. It
does not calculate buildable or usable land. Core validates and prepares the
request once. Lab keeps that prepared result and one incremental candidate search
session for the whole run. For room types with explicitly requested sizes, the
run's preprocessing configuration excludes those types from majority-size
normalization so the submitted sizes are preserved. This override does not alter
the saved profile; Core still rejects missing size references and infeasible inputs.

Each trial runs circulation, validates the cleaned candidate's matching solver
specification, and scores the candidate using the original prepared specification,
as in P01A. Circulation or specification rejection consumes a trial, records zero
with `usable=False`, and cannot be selected. A valid candidate at or above the
target starts generation. Identical cleaned candidates and specifications share one
attempt budget. When the search budget ends, the best valid candidate that has not
already received attempts is tried once as fallback, if time remains.

Each independent attempt starts from that candidate: initial solve, Refinement A
for the selected number of rounds, post-processing with the last successful solver
profile, openings, then official floor-plan scoring. No Refinement B or geometry
changes after openings are performed. The final scoring profile enables its one
`floor_traffic_quality` evaluator and its group for this run. The saved profile is
not changed. A profile missing that evaluator fails the run. Attempt-specific
solver seeds derive from the initial profile seed, candidate trial and attempt
number; parallel CP-SAT runs are not guaranteed to reproduce identical results.

Defaults are 100 candidate trials, candidate target 70, floor-plan target 85,
two attempts per candidate, one refinement round, 120 seconds, and detailed
diagnostics enabled. The scores are provisional research thresholds, not calibrated
recommendations. Only a completed plan with `passed_critical` true is eligible.
The best eligible result is retained; reaching the floor-plan target stops the run
immediately. There is no minimum fallback score.

Active execution uses one monotonic deadline starting before preprocessing and
excluding queue time. Remaining time caps each solver and opening solve. A
supervised process contains Core computation; Lab's worker owns the database and
persists candidate, stage, attempt and best-result observations as they arrive.
On expiry or cancellation it terminates the child and preserves observations
completed within the deadline. Compute time and shutdown overhead are recorded
separately. A cancellation is marked `terminated`; startup recovery marks abandoned
runs and attempts interrupted. Normal exhaustion can return `no_floor_plan_found`.
Outcome (`ideal_plan_found`, `best_plan_returned`, or `no_floor_plan_found`) is
separate from the stop reason; failed and cancelled runs retain observations.

The result workspace shows stage snapshots, candidates, attempts, scoring, traffic
paths and diagnostics. Copy the best plan in the version 1 portable format for
E02B, E02C and E01A. Failed and critical-failing attempts are inspectable but are
not eligible for the best result. Detailed diagnostics can be disabled while
candidate identity, required snapshots, failures and final scoring remain recorded.

Run headlessly from `fpg-lab/` with an isolated migrated database:

```powershell
python -m scripts.run_experiment --flow p02a --database-url sqlite:///./data/p02a.db --request request.json --trial-count 100 --candidate-target 70 --floor-plan-target 85 --attempts-per-candidate 2 --refinement-rounds 1 --time-limit 120 --output data/p02a-result.json
```

The same input validation and orchestration are used by the UI and headless
runner. `--timeout` is the headless caller's separate wait limit; it requests
cancellation when reached. Omit `--request` to use the runner's sample request.

## Phase 2 bounded evaluation (2026-11-29)

These are single-seed research observations on the current local CPU, with a
15–18 second run limit and 3–5 candidate trials. They check integration and
responsiveness; they do not estimate success rates or calibrate defaults.

| Request | Trials | Best candidate | Attempts | Best eligible plan | Outcome / stop | Compute |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| Super-minimal | 2 | 78.5 | 1 | 98.0 | Ideal / score reached | 9.0 s |
| Minimal | 5 | 59.1 | 1 | 98.5 | Ideal / score reached | 9.1 s |
| Average | 5 | 51.5 | 1 | 95.8 | Ideal / score reached | 15.6 s |
| Large | 3 | 51.9 | 2 | None | No plan / trial limit | 15.3 s |
| Deliberately infeasible | 0 | — | 0 | None | Structured preprocessing failure | 1.6 s |

The three eligible plans passed critical evaluation and reached the configured
85 target. The large request had one initial solver failure and one completed
score of 33.3 that failed critical checks, so neither was eligible. The average
request's final score contained exactly one completed `floor_traffic_quality`
evaluation with seven routes; initial solve, refinement, post-processing and
openings took 5105, 2106, 24 and 5918 ms respectively.

On the same super-minimal request and seed, changing the candidate threshold from
70 to 90 changed acceptance from threshold to fallback; both runs returned a
critical-passing plan (98.0 and 97.4). This single paired comparison does not
justify changing the provisional threshold. A one-second limit stopped during
preprocessing, recorded `overall_time_limit_reached`, and completed with no plan.
At candidate target 90 and floor-plan target 100, one versus two attempts on the
same one-trial request took 8.9 versus 16.0 seconds. Both returned critical-passing
plans; the two-attempt run improved the best score from 96.6309 to 96.6389. This
single-seed comparison does not establish that the extra attempt is worth its time
cost generally.

Focused P02A input/configuration, orchestration and revision-14 migration checks
pass. The existing broader Lab database maintenance suite still has failures in
legacy profile fixtures; those failures prevent claiming full maintenance
regression coverage. Phase 2 verification ran 27 focused Lab tests successfully;
the complete Lab suite had 83 passes and 9 failures. Failures include legacy
schema/profile migration fixtures and an existing P01C openings case. The Core
suite had 210 passes, 5 failures and 2 errors, including documentation inventory,
scoring and public flow checks. These broader failures remain blockers for
consumer-readiness sign-off and were not changed as part of P02A evaluation.

Readiness: the integrated P02A path works on minimal and average examples and
persists critical-passing outputs, but it is not ready for consumer application
integration sign-off. Large-request reliability under the two-minute default is
not established, migration regressions need repair, and representative runs need
multiple seeds before score thresholds or attempt defaults can be recommended.
No profile tuning is recommended from this small sample.
