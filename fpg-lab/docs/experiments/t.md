# T series — removable trials

A T (Trial) experiment evaluates a substantial, not-yet-adopted implementation.
E experiments focus on research questions; P prototypes exercise integrated
flows. T describes an isolation boundary, not a different kind of research
question or a mandatory execution lifecycle.

## Ownership

- Each trial lives in its own package inside `fpg_lab/t_series/`, including
  its experimental algorithms, settings, optional dependencies, entry points,
  tests, research notes and generated results as needed.
- Trials may use supported Core APIs and shared Lab components, profile and
  template readers, visualization and utilities. Treat shared saved settings as
  inputs; keep trial-specific settings and persistent observations local.
- Core, shared Lab services, and E/P experiments must not import or rely on
  trials. Avoid dependencies between trials and on E/P-specific internals.
- Do not add trial-specific dependencies to the default Lab/Core installation,
  tables or migrations to the shared database, or fields to shared profiles.
  A trial may own its own file storage or database. Keep generated data ignored.
- Each trial owns its run, cancellation and result handling. Reuse shared UI
  components and suitable shared utilities; do not require the E/P runner.

## Discovery and UI

The Lab home page optionally loads the T-series package. That package discovers
child packages named like `t01a`, `t02a` or `t01b` and calls each package's
`register_pages(runtime)`. This function registers the trial's exact page
routes (starting with `/experiments/<id>`) and returns its title and short
description for the catalogue. Registration happens before the shared dynamic
experiment routes. Keep package initializers and registration lightweight:
import experiment implementations and optional dependencies only when opening
or executing that trial. Handle a missing trial dependency on its own page.

Use the existing [UI standards](../UI_STANDARDS.md), including shared
`shell`, `action_button`, `ResultWorkspace` and visualization where useful.
A planning-stage trial may expose a placeholder with execution disabled.

## Evaluation and removal

Use repeatable inputs, effective settings and seeds. Record observations within
the trial and compare against an appropriate baseline. Add a trial-local
headless entry point when executable research begins; it need not use the shared
E/P CLI.

To discard a trial, stop its execution and delete its package directory (export
any results worth retaining first). Discovery will no longer list or register
it on the next Lab start. The whole T-series directory can also be removed.
Neither operation should require a Core change, shared database migration,
profile edit, or E/P code change. Update the catalogue if permanently retiring a
documented trial. Verify that normal Lab pages and E/P registration still work.

If evidence supports adoption, plan a separate, deliberate promotion into
Core, with supported contracts, tests, and consumer integration. The trial is
not a permanent alternate implementation that shared Lab workflows depend on.

See the [experiment catalogue](../EXPERIMENTS.md) and [Lab architecture](../ARCHITECTURE.md).
