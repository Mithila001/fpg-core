# M-A-1 — Flagship Solver Workspace

Initial baseline: E-02-A's hint-map editing, initial solver attempts, optional
refinement, post-processing, scoring, result canvas, diagnostics, retry and
portable plan export. The implementation and worker are owned by this package,
not imported from E-02-A. Shared Core APIs, configuration codec, portable input
validation and generic Lab UI components are reused.

Open M-A-1 on the Lab index, or run it without initializing SQLite from the
Lab environment:

```sh
python -m fpg_lab.m_series.ma1
```

Standalone URL: http://127.0.0.1:8081/ (optional `--port`).

## Local data

- `configuration.default.json`: independent, version-controlled copy of the
  baseline solver, post-processing and scoring settings.
- `data/state.json`: named editable local profiles, saved hint maps and setup
  controls. Edit a selected profile in the setup UI; change its name to save a
  new local profile. The existing shared codec's E02A-compatible mapping
  preserves scoring behavior (no floor-traffic evaluator without openings).
- `data/runs/<id>.json`: immutable input snapshots, incremental results, statuses
  and errors. Run retry uses the saved snapshot, not the current profile or maps.

Generated data is ignored by Git. File updates are atomic and serialized within
the process; an advisory lock excludes a second runtime using the same data
directory. Interrupted runs are recovered at startup. The single local worker
checks termination between solver calls and stages; an in-progress Core call
may finish before termination is observed. No SQLite records are imported
automatically; import portable hint-map JSON to begin.

Run focused tests from the Lab environment:
```sh
python -m pytest fpg_lab/m_series/ma1/tests -q
```

See the [M-series policy](../../../docs/experiments/m.md).

## Post Process inspection

The run workspace has a Post Process view with Before/After geometry, room flexibility, targets and contact walls, candidate alternatives and applied repairs. The measurements come from the saved wall-extension DEBUG trace; older runs may lack the new diagnostics. The shipped M-A-1 default enables a 10% maximum size excess and two cumulative distinct extensions per room. Existing saved profiles retain their own values; edit or recreate the profile to adopt the new defaults.

For the reasons behind the repair strategy, geometric examples, agreed constraints
and experimental limits, see the [M-A-1 wall-extension design rationale](../../../docs/experiments/ma1-post-processing.md).
