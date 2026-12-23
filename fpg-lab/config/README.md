# Lab configuration

[lab.toml](lab.toml) holds workspace defaults. Set overrides in
`config/local/lab.toml` or use the `FPG_LAB_HOST` and `FPG_LAB_PORT` environment
variables. Set `FPG_LAB_HOME` to choose a different Lab directory for configuration
and generated data.

Series-wide settings belong with the relevant [series](../src/fpg_lab/experiments/README.md)
when a series needs them. Experiment files stay with their experiment. Use TOML
for new settings. Existing JSON profiles, presets and portable inputs keep their
original format in Phase 1.

M-A-1, M-A-2 and T03A ship their existing state or setups in the experiment
`config/` directories. The app writes changes to `config/local/<id>/`.
T01A and T02A read templates from `config/local/trial-catalog.json` when present
and use bundled starter templates otherwise. A migrated catalogue can also include
T01A comparison profiles. Shared templates and profiles from the older local
database are preserved separately in `config/local/trial-catalog.legacy.json`.
T01A and T02A keep unsaved setup drafts in the browser session. Use the same
origin and browser tab to continue an existing draft.

Generated runs belong in `data/<id>/`. Both `config/local/` and generated
data are excluded from Git.
