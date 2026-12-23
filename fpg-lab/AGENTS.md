# FPG Lab instructions

Follow the [root instructions](../AGENTS.md). Lab owns experiment execution,
configuration, results and UI. Import documented Core APIs. Work from the
[Lab setup](README.md), then use the [catalogue](docs/EXPERIMENTS.md) and the
experiment's own guide. Follow [architecture](docs/ARCHITECTURE.md),
[configuration](config/README.md), and [UI standards](docs/UI_STANDARDS.md)
where applicable.

Use the [Lab experiment skill](../.agents/skills/fpg-lab-experiments/SKILL.md)
and the affected [Core contract](../docs/reference/README.md). Preserve
experiment IDs and saved parameter values. Choose focused checks in scope.
Before building a new visualization, inspect and reuse the
[shared floor-plan canvas](src/fpg_lab/ui/visualization/README.md) where applicable.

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