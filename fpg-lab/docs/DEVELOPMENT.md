# Lab development

Use the [Lab environment](../README.md). Verify the
[Core contract](../../docs/reference/README.md) when changing the integration.
`python -m scripts.verify_fpg_core` checks imports and configuration mapping.
`python -m fpg_lab list` discovers packages without initializing NiceGUI.

## Read experiment runs

Ordinary saved runs are under `data/<series>/<id>/runs/<run_id>/`. Each has:

- `metadata.json` with a version and lightweight status and discovery fields.
- `configuration.json` with the effective inputs and settings.
- `results.zlib` with structured results encoded as compressed JSON.
- `observations/<bucket>/<index>.zlib` for independently retrievable trial
  observations or T03A comparison cases when applicable.

The foundation publishes each file through atomic replacement. Readers may see
the previous metadata momentarily while a live run updates. Each metadata
update is published after its payload. T02A's unsaved mode retains one temporary
run in process memory. Old SQLite and Phase 1 result formats do not need to be
imported. Configuration migration is described in the [configuration guide](../config/README.md).

From Lab, run `python -m fpg_lab runs t02a` to list saved runs or
`python -m fpg_lab show t02a <run_id> --detail` to load one run. Add
`--observation <index>` instead of `--detail` to load an individual record.
T01A and T02A number observations from 1. T03A numbers comparison cases from 0.
Use the [experiment catalogue](EXPERIMENTS.md) for direct execution commands.
