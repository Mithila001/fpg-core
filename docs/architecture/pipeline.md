# Floor-plan generation pipeline

Core offers independent computational features; the consumer chooses how to compose them and owns time budgets, retries, persistence and orchestration.

```text
Land preparation ? floor-plan preprocessing ? candidate exploration
  (search ? circulation ? candidate scoring)
  ? initial CP-SAT generation ? optional refinement rounds
  ? post-processing ? opening generation ? final floor-plan scoring
```

Land preparation produces a buildable polygon and a usable rectangle. Preprocessing selects a floor and prepares room specifications, potential hallways and the exact candidate grid. Search proposes hints; circulation routes relationships and removes unnecessary hallway hints. Candidate scoring receives the cleaned candidate, the full preprocessed specification and `FinalCirculation`. Solver preparation filters that specification to the retained hallway identities. Initial solving uses hints; refinement uses an existing plan. Post-processing can mutate geometry and uses the shared room specification and its own repair configuration, independently of solver constraints. Openings follow geometry changes; final scoring can use doors for traffic routes.

## Consumer-owned orchestration

A consumer may run candidate search incrementally, evaluate candidate usability,
attempt generation for selected candidates, retain plans that pass critical
scoring, and stop when its own budget or acceptance condition is reached. It may
also define a fallback candidate. Core provides the feature operations and typed
handoffs; it does not choose trial budgets, acceptance thresholds, retry counts,
fallback rules, deadlines, or result-selection policy. A bounded consumer search
does not try every candidate or guarantee a globally optimal floor plan.

The [contracts](contracts.md) explain ownership; the [feature reference](../reference/README.md) supplies exact inputs and results. Geometry Analysis provides measurements to scoring and post-processing, which independently decide quality and modifications.
