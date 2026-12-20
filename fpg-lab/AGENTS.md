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


## Implementation Continuity and Completion

When the user authorizes implementation of a complete plan, treat all approved phases and deliverables as one execution scope.

- Maintain a checklist of outstanding requirements.
- Continue autonomously between implementation phases.
- Do not terminate execution after completing an intermediate milestone.
- Do not request repeated authorization for work already approved.
- Do not confuse passing tests with completing the requested functionality.
- Do not leave required functionality as placeholders or stubs.
- Before concluding, compare the actual implementation against the complete approved requirements.

Only stop when the authorized scope is complete, a genuine blocker prevents further progress, an execution limit is reached, or additional user permission is required.

When encountering a localized blocker, continue with independent remaining tasks where possible.

This rule does not override explicit requests for phased approval, implementation-only work, or mandatory permission boundaries.