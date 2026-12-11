# M series — main flagship experiments

M (Main) experiments are the Lab's flagship research implementations, inspired
by concepts established in E, P and T. They consolidate more stabilized and
finalized approaches for rapid R&D, rather than testing quick, unproven ideas
as T does. A flagship can evolve independently; it is not a production Core API.

## Isolation and naming

- Each flagship owns its implementation, local settings, persistent data,
  execution lifecycle, tests and research notes in `fpg_lab/m_series/`.
- Follow the [T-series isolation principles](t.md): use supported Core APIs
  and generic Lab utilities; Core and other experiments must not depend on
  flagship internals. Do not add flagship-specific shared DB tables, migrations,
  profile fields or dependencies. Prefer experiment-owned storage.
- Optional discovery registers exact routes before shared E/P routes. Display
  codes follow M-A-1, M-A-2, M-B-1; package and route IDs are `ma1`, `ma2`,
  `mb1`. Removing a package removes its registration on the next Lab start.

## M-A-1 — flagship solver workspace

[M-A-1](../../fpg_lab/m_series/ma1/README.md) begins as an isolated copy of
E-02-A: import/edit portable hint maps, generate using CP-SAT, optionally refine,
post-process, score, inspect stages and export a portable floor plan.
The baseline behavior is retained for later improvements.

All profiles, setup settings, hint maps and run snapshots/results are owned by
M-A-1 as JSON. No data is read from or written to the shared SQLite database,
and no existing database records are migrated. The ordinary Lab host still
initializes its own database for E/P; the standalone entry point starts only M-A-1.

M-A-1 is also the inspection workspace for bounded wall-extension repair. The
[wall-extension design rationale](ma1-post-processing.md) records why this
approach was selected, which geometric outcomes are desirable and which
limitations are intentional.
