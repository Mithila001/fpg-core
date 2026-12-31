# Lab development

## Ownership and processes

`src/fpg_lab/foundation` owns generic configuration, serialization, run
persistence and activity tracking. `workspace_manager` reads TOML and owns
child process startup and shutdown. `ui` owns the dashboard and optional
general page components. Labs run from a checkout. Setuptools installs only
`src/fpg_lab`; each workspace explicitly provides its own source tree.

Each workspace contains `workspace.toml`, a README, `infrastructure`, and
`experiments/<series>/<id>`. Core-backed workspaces also contain
`core/fpg_core`; independent workspaces set `requires_core = false`. The
launcher starts a fresh interpreter using Lab's `sys.executable` and prepends
only the selected workspace sources. For Core-backed workspaces it also inserts
and validates that workspace's Core before importing experiments. Independent
workspaces never resolve or import `fpg_core`. Imports flow from experiments to
their own infrastructure, optional workspace Core public APIs, and generic Lab
services. V1's T03A uses V1's MA2 pipeline for comparison. An experiment can
share helpers within its series.

The dashboard and worker bind to local addresses. A dashboard opens one worker
on a loopback port, checks readiness, and navigates to the experiment's route.
Switch within a workspace to reuse its worker. Across workspaces, the old one
accepts shutdown only when queued and running work is clear. When the dashboard
closes or exits unexpectedly, the worker detects the end of its ownership pipe,
waits for activity to finish, and exits. Keep workspace pages under the same
local browser session as the dashboard. Standalone M-series and P03A UI commands
run separate servers for development.

## Choose or create a workspace

Use an existing workspace when your experiment uses its Core and configuration
contracts. Use a new workspace to change a Core contract, isolate a branch of
Core development or vary an integration that must evolve with that snapshot.

1. Add a lowercase directory under `workspaces` and a `workspace.toml` whose
   `id` matches the directory. Omit `requires_core` or set it to `true` for a
   Core-backed workspace. Set `requires_core = false` only for code that has no
   runtime or import dependency on FPG Core.
2. For a Core-backed workspace, copy `src/fpg_core` from the official revision
   or another workspace's `core/fpg_core` into its own `core/fpg_core`, including
   package resources, and record `[core]` revision, version and modifications.
   Independent workspaces do not create a Core path or `[core]` table. Record
   provenance and workspace purpose in the README. The `legacy_layout` flag
   belongs to V1's migration.
3. Copy only the infrastructure the workspace needs. Put domain validation,
   configuration codecs, Core payload rendering and feature integrations here.
   Check that the shared virtual environment's dependencies are compatible.
4. For Core-backed workspaces, run `python -m fpg_lab workspace <id> core-path`
   and expect a path inside that workspace's `core/fpg_core`. For independent
   workspaces, `core-path` reports that Core is not used; the Lab-wide verifier
   runs the workspace's `infrastructure.evaluation.verify` check instead. Run
   `python -m scripts.verify_fpg_core` for all registered workspace checks. A
   Core-backed workspace can set `core_check` to the dotted module that verifies
   its own contracts. Without it the verifier checks its workspace Core path.

## Add or maintain an experiment

1. Add an importable `experiments/<series>/<id>` package and README in the owning
   workspace. Put experiment-specific settings, algorithms, pages and tests
   there. Use established series conventions and add shared series helpers
   only where they have a caller.
2. Add `experiment.toml` with `id`, `title`, `description`, and `ui`. For UI
   experiments, implement `register_pages()` and register `/experiments/<id>`.
   Reuse shared UI when it fits. Follow the [UI standards](UI_STANDARDS.md).
3. Add a `__main__.py` for headless execution. Run
   `python -m fpg_lab run <workspace>/<id> --help` and use
   `python -m fpg_lab workspace <id> test path/to/tests` for focused tests.
   Scripts that import workspace packages can run with
   `python -m fpg_lab workspace <id> scripts.<module>` from the Lab checkout.
4. Use [Lab configuration layering](../config/README.md). Use
   `fpg_lab.foundation.run_storage` for workspace-scoped persistence. Register
   asynchronous computation with `activity.work()` for the entire job and
   use `activity.submit()` or `activity.thread()` for background jobs so queued
   work also holds ownership. Wait for the final writes before releasing ownership.

## Inspect saved runs

Files live at `data/<workspace>/<series>/<id>/runs/<run_id>/`. Each run has
`metadata.json`, `configuration.json` and `results.zlib` when applicable.
Trial observations or comparison cases may appear at
`observations/<bucket>/<index>.zlib`. State and run files use atomic replacement
and publish metadata after payload updates. T02A also supports one unsaved
run held in memory.

Use `python -m fpg_lab runs v1/t02a` to find run IDs and
`python -m fpg_lab show v1/t02a <run_id> --detail` to read a run. Replace
`--detail` with `--observation <index>` for a single observation. T01A and
T02A observations start at 1 and T03A comparison cases at 0. Prior run and
configuration locations are covered in the [migration guide](../config/README.md).

## Promote an improvement

Compare the selected change with current official Core and isolate the reusable
behavior from research orchestration. Promote only with authorization. Apply it
to `src/fpg_core`, verify Core independently, and update its public contracts and
manifest if needed under the [root rules](../../AGENTS.md). Update a workspace's
snapshot deliberately once it needs and supports the promoted version. Record the
new origin and run focused tests for that workspace.
