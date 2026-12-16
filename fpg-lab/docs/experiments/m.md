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

[M-A-1](../../fpg_lab/m_series/ma1/README.md) evolved from E-02-A into an
isolated, requirements-driven solver workspace. It reuses preprocessing directly,
selects a fixed or random hallway count (1–10), estimates minimum coverage and
runs CP-SAT without Phase 1. It owns its experimental constraint policies,
optional refinement, post-processing, opening generation, scoring, result inspection and export. Opening policies and the dedicated Openings view are local to M-A-1; reusable Core support is opt-in.

Profiles and setup settings are owned by M-A-1 as JSON; run snapshots and results
are stored as compressed JSON. No data is read from or written to shared SQLite. The ordinary Lab host
still initializes its own database for E/P; the standalone entry point starts
only M-A-1. Flagship improvements take priority within their isolated scope.

M-A-1 is also the inspection workspace for bounded wall-extension repair. The
[wall-extension design rationale](ma1-post-processing.md) records why this
approach was selected, which geometric outcomes are desirable and which
limitations are intentional.

The [architectural evaluation policy](ma1-evaluation.md) applies only to MA1's
completed plans after successful openings. The Core algorithms are opt-in;
geometry and voids are gates and the Evaluation view exposes individual quality
measurements and E01A-inspired walking coverage.

## M-A-2 — shared generation pipeline

[M-A-2](../../fpg_lab/m_series/ma2/README.md) owns its own profiles, presets and run data. Its interactive workspace and direct Python interface share a generation pipeline. The [architecture note](ma2-architecture.md) describes execution and storage responsibilities. MA1 design notes remain inherited rationale where applicable.
