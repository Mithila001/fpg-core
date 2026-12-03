# T01A — Quality-Diversity Candidate Search

**Status: planning placeholder.** Open T-01-A from the Lab home page. The
page uses shared Lab UI components; execution is disabled until the trial is
implemented.

## Research goal

Evaluate basic MAP-Elites with Gaussian mutation as an alternative to the
existing Optuna candidate search. Keep the experimental implementation here
until evidence justifies adoption into Core. Reuse existing preprocessing,
circulation, candidate scoring and CP-SAT contracts. Compare against P01A and
the existing generation workflow using equivalent inputs, settings and budgets.

## Implementation plan

The [two-phase implementation plan](implementation/README.md) records the
agreed search, diversity and UI design, proposed initial defaults, and focused
validation. Implement Phase 1 in full, then execute Phase 2 once.
Architectural effectiveness and parameter tuning remain experimental.

The proposed library is `pyribs` (GridArchive, GaussianEmitter, Scheduler).
No dependency, algorithm, configuration defaults, or evaluation result has been
introduced yet. Add implementation modules, optional dependency declarations,
tests and research notes here when the decisions are made. Keep generated
observations in the ignored `results/` directory.

Follow the [T-series policy](../../../docs/experiments/t.md). Removing this
package removes its runtime registration on next startup. The normal Lab and
other experiments must not depend on it.
