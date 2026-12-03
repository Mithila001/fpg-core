# T01A — Phase 2: Focused validation

Temporary validation plan for `feature-b`. Start only after [Phase 1 — Full implementation](t01a-phase-1.md) is complete. Delete these temporary plans after implementation and validation; preserve actual operating instructions and findings in permanent trial documentation.

## Validation scope and checks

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

