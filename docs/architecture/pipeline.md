# Floor-plan generation pipeline

Core offers independent computational features; the consumer chooses how to compose them and owns time budgets, retries, persistence and orchestration.

```text
Land preparation ? floor-plan preprocessing ? candidate exploration
  (search ? circulation ? candidate scoring)
  ? initial CP-SAT generation ? optional refinement rounds
  ? post-processing ? opening generation ? final floor-plan scoring
```

Land preparation produces a buildable polygon and a usable rectangle. Preprocessing selects a floor and prepares room specifications, potential hallways and the exact candidate grid. Search proposes hints; circulation routes relationships and removes unnecessary hallway hints. Candidate scoring receives the cleaned candidate, the full preprocessed specification and `FinalCirculation`. Solver preparation filters that specification to the retained hallway identities. Initial solving uses hints; refinement uses an existing plan. Post-processing can mutate geometry and uses the shared room specification and its own repair configuration, independently of solver constraints. Openings follow geometry changes; final scoring can use doors for traffic routes.

## Example: incremental consumer orchestration

Lab's P02A evaluates candidates incrementally and records rejected observations as unusable. It attempts generation for distinct usable candidates meeting its configured candidate threshold. Among completed plans passing critical scoring it retains the highest final score and stops when its ideal final score is reached. If the trial budget ends without an ideal result and time remains, it attempts the highest-scoring usable candidate not already attempted once as a fallback; there is no minimum fallback score. If no completed plan passes critical requirements, there is no acceptable plan. This bounded search does not try every candidate or guarantee a globally optimal floor plan.

The [contracts](contracts.md) explain ownership; the [feature reference](../reference/README.md) supplies exact inputs and results. Geometry Analysis provides measurements to scoring and post-processing, which independently decide quality and modifications.
