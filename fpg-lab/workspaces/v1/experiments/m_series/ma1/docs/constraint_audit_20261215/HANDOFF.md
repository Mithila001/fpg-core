# Prompt for the local coding agent

Use the following after reading this audit's completed README and results. It
continues the investigation; it does not authorize production edits outside the
existing experiment boundary.

---

Improve MA1 floor-plan solver performance while preserving its intended hard
rules, mathematical preferences, capabilities, room identities, coordinate
precision and room for diverse outputs. Focus on initial floor-plan generation
and the solver's refinement stages. One common implementation must continue to
support normal generation and future hint-driven generation. RL training and
opening generation are outside this task.

You have a maximum five-hour work budget. Prefer a small, well-supported outcome
over many speculative changes. Continue autonomously within the established
boundary, and give me a short final explanation backed by reproducible evidence.

## Existing evidence

Start with
`fpg-lab/src/fpg_lab/experiments/m_series/ma1/docs/constraint_audit_20261215/README.md`.
The folder contains a complete hard/soft/shared-geometry review, working isolated
formulations, counterexample checks, existing regression results, matched native
benchmarks and their failures. `results_summary.json` and its CSV are the final
numeric summary. `evidence.zip` contains the raw run records and solver logs.
`portability_notes.md` explains local reproduction with matched local controls.
The Git checkout contains reports/code/aggregate results; raw snapshots and run
records are in the accompanying downloadable bundle. Extract that bundle into
this directory before reproducing the saved cases.

The reviewed source is feature-a commit
`8ca1cbf3c6b677981b59ee9d41060836133bcee6`. Compare the current source first and
identify changes that affect the evidence. Use the findings as evidence and
starting implementations, not as a restriction on your reasoning. Do not repeat
the complete audit just to reconstruct information already supplied. Investigate
remaining uncertainties that materially affect the adoption decision.

## Boundaries and acceptance

All writes must remain in your disposable subfolder beneath
`fpg-lab/fpg_lab/m_series/ma1`. Keep temporary data and test output there as well.
Read other project files as needed. If a clean production change would belong
outside that folder, prepare a reviewable patch there; do not apply it outside
the authorized boundary. Production code must never depend on the disposable
research folder or its process-wide patch installers.

Preserve public contracts, Lab-to-Core dependency direction, integer rounding,
optional-room semantics, configurable rule behavior and infeasibility
diagnostics. Do not trade quality or capabilities for speed by changing rules,
weights, resolution, room choices, hints or refinement tolerances. Keep the
existing bathroom front-exposure policy/evaluator disagreement visible as a
separate issue; do not silently change policy during an equivalent optimization.

Measure comparable work under the same inputs and environment. A lower model
size, faster first feasible layout or retrospective time to a control score is
not automatically a shorter normal generation run. Keep timeouts, failures,
regressions and per-component tradeoffs in the evidence. The evaluator is still
developing, so use it as supplementary evidence alongside original-model
acceptance and independent geometry checks. Preserve the distinction between
allowed layout diversity and the distribution a timed search actually samples.

The eventual environment is roughly two vCPUs and 2 GB RAM on Ubuntu. Record
actual resource conditions; do not certify that environment from worker count
or solver-process memory alone. Verify refinement from common starting geometry
when a shared helper changes. Do not compare scores from different profiles.

## Tools and deliverable

Use the installed `benchmark-optimization-loop` and
`python-performance-optimization` skills where relevant. Use connected Serena
for focused symbol, reference and caller discovery; verify the active import
and MA1 override paths against source. Use ordinary search/read tools when more
appropriate. Official solver documentation and primary research may inform new
ideas, but project measurements decide whether they help here.

Deliver the strongest admissible implementation or proposed patch, its exact
scope and integration impact, measured benefit, remaining regressions or
uncertainties, and runnable verification commands. Clearly separate what is
ready to adopt from what remains experimental. If no candidate meets the full
acceptance requirement, state that directly and retain the useful formulations
and negative evidence instead of inventing a speedup or weakening acceptance.
