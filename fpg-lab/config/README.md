# Lab configuration and migration

[lab.toml](lab.toml) sets dashboard host and port. Override them in
`config/local/lab.toml` or with `FPG_LAB_HOST` and `FPG_LAB_PORT`.
Set `FPG_LAB_HOME` to a directory for a separate `config/` and `data/`.
Workspace sources always come from the Lab checkout.

Workspace experiment configuration layers from lowest to highest priority:

1. The named table in `config/local/<workspace>/experiment-defaults.toml`.
2. The same named table in the optional experiment series `series.toml`.
3. The experiment's bundled TOML document.
4. `config/local/<workspace>/<id>/<filename>`.
5. Explicit caller overrides.

Quote the filename as a table key, such as `["configuration.toml"]`.
Nested tables merge by key and arrays and scalar values replace earlier values.
An explicit CLI config or profile path supplies a full document. Use
`{ __fpg_null__ = true }` for explicit nulls in Lab TOML.

MA1, MA2 and P03A write named profiles, requirements presets and UI preferences
in `config/local/<workspace>/<id>/state.toml`. They use their bundled state if
there is no local state. V1 T03A saves named arrangements in
`config/local/v1/t03a/setups.toml`. T01A and T02A read the optional
`config/local/v1/trial-catalog.toml`. Legacy JSON state is imported into
equivalent TOML alongside the JSON when first read.

## Existing Lab checkouts

Stop any older Lab server before first use of the migrated checkout. V1 copies
legacy `config/local/<id>/` and the active trial catalogue when first opened,
and seeds its workspace defaults from the former Lab-level experiment defaults.
Existing runs under `data/<series>/<id>/runs/` copy on first access into
`data/v1/<series>/<id>/runs/`, including from the `runs` and `show` commands.
Allow disk space for that copy. New writes and run recovery apply to the
workspace copy. Original files remain available and an existing destination
takes precedence. Separate historical SQLite formats stay in their original
locations. The migration does not copy run history to V2.

P03A has bundled copies of MA2's shipped values and presets. The migration
of this checkout also seeded its ignored local state from the pre-migration
MA2 local state. To opt into the same one-time seed on another checkout before
using P03A, copy the old `config/local/ma2/` directory into
`config/local/v2/p03a/` while the destination is absent. Any future changes
to either state apply only to that workspace.
