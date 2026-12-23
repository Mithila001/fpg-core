# Lab development

Use the [Lab environment](../README.md) and run from **fpg-lab/**.
Check the [Core contract](../../docs/reference/README.md) before changing the
Lab integration. `python -m scripts.verify_fpg_core` checks public imports and
configuration mapping without generating floor plans. Use an experiment's
focused tests for behavioral changes when runtime validation is in scope.

Keep committed presets with the experiment. Use temporary output targets for
tests and keep runs under `data/<id>/` for ordinary use. The [configuration guide](../config/README.md)
describes the persisted profile and setup locations.

The former Lab SQLite runtime, E/P CLI, and training project were retired in
Phase 1. [Active experiments](EXPERIMENTS.md) document their current commands.
