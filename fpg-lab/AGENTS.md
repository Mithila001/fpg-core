# FPG Lab instructions

Follow the [root instructions](../AGENTS.md). Lab owns orchestration, UI and
research data. Import only supported Core APIs. Keep Core independently usable.
Use the Lab environment and isolated SQLite targets for checks. Stop Lab before
migration or reset. Persist configuration through the profile service and keep
run inputs and drafts separate from saved profiles.

- Setup and entry points live in the [README](README.md).
- Before changing data or lifecycle behavior, read [architecture](docs/ARCHITECTURE.md)
  and [development](docs/DEVELOPMENT.md).
- For an experiment, use the [catalogue](docs/EXPERIMENTS.md) and the relevant family
  note. For UI work, apply the [UI standards](docs/UI_STANDARDS.md).
- For T-series trials, follow the [isolation policy](docs/experiments/t.md).
  Unproven reusable algorithms may live in the trial, but no Core, E/P or shared
  Lab implementation may depend on them. Do not add trial-specific settings,
  dependencies or tables to the shared configuration, installation or database.
- For M-series flagships, follow the [M-series policy](docs/experiments/m.md).
  Apply the same isolation boundary as T, with experiment-owned data and execution.
- Use the [Lab experiment skill](../.agents/skills/fpg-lab-experiments/SKILL.md)
  and the affected [Core contract](../docs/reference/README.md).

Run focused tests and the Core verifier for integration changes. Keep the
affected documentation current and report outstanding verification.
