# Lab architecture

Core supplies reusable floor-plan algorithms and public contracts. Lab depends on
the [public Core API](../../docs/API_GUIDE.md) and owns experiment policy,
orchestration, configuration, results and presentation.

- Foundation holds shared input types, configuration mapping and persistence
  helpers. It can be imported without NiceGUI.
- Experiments own their algorithms, execution, settings, and experiment-specific
  views. T03A explicitly uses M-A-2's headless generation pipeline for comparisons.
- UI discovers opt-in M and T pages and renders the catalogue. Experiment
  runtimes and workers own execution, and stores own persistence.
- CLI and experiment-local Python entry points are independent of the catalogue.

See the [series guide](../src/fpg_lab/experiments/README.md),
[configuration locations](../config/README.md) and
[Core snapshot policy](../packages/README.md).
