# Lab configuration

[lab.toml](lab.toml) sets workspace defaults. Add machine-specific UI settings
to `config/local/lab.toml`. `FPG_LAB_HOST` and `FPG_LAB_PORT` override the
merged UI values. Set `FPG_LAB_HOME` to move local configuration and run data.

Experiments bundle named TOML documents. Where useful, layer a document in
this order:

1. The named table under `experiment_defaults` in Lab settings.
2. The same named table in the series' optional `series.toml`.
3. The experiment's bundled TOML document and optional override in `config/local/<id>/`.
4. Explicit overrides from a caller.

Use quoted filenames as table keys, for example
`[experiment_defaults."configuration.toml"]` in Lab settings or
`["configuration.toml"]` in a series file. Nested tables merge by key.
Arrays and scalar values replace earlier values. An explicit CLI --config or
--profile path supplies the full document.

MA1 and MA2 keep named profiles, presets and workspace preferences in
`config/local/<id>/state.toml`. When no local state exists, the store reads
the experiment's bundled state. T03A saves named arrangements in
`config/local/t03a/setups.toml`. A first read can import Phase 1 state,
setups or catalogue JSON into equivalent local TOML alongside the original.
T01A and T02A use templates and comparison profiles from
`config/local/trial-catalog.toml` when present. The separate
`trial-catalog.legacy.toml` preserves the earlier catalogue.

TOML has no null type. In Lab documents, `{ __fpg_null__ = true }` preserves
an explicit null, such as an unspecified random seed. Use normal TOML
booleans, numbers, strings, arrays and tables for other settings. Portable
request and candidate JSON and run snapshots remain JSON.

Run metadata, effective configuration and generated results are stored separately
under [Lab data](../docs/DEVELOPMENT.md). The local configuration and generated
data directories are excluded from Git.
