# Lab architecture

Core supplies reusable floor-plan algorithms and public contracts. Lab consumes
the [public Core API](../../docs/API_GUIDE.md) and owns experiment execution,
configuration, result storage and presentation.

Foundation provides discovery, configuration layering, process ownership and
JSON/Zlib persistence. It imports neither experiments nor UI. CLI and the
catalogue consume the same discovery results, and the catalogue registers
only packages exposing pages. Direct Python and CLI execution can use Lab
without starting NiceGUI.

Experiments own their algorithms and lifecycle policies. The two M flagships
share the state and run adapter. T03A consumes M-A-2's headless pipeline for
comparison, with its own configuration and stored results. The common
[floor-plan canvas](../src/fpg_lab/ui/visualization/README.md) renders geometry and
accepts optional presentation layers. Experiment adapters choose those layers.

See [configuration](../config/README.md), [result storage](DEVELOPMENT.md) and
[Core snapshot policy](../packages/README.md).
