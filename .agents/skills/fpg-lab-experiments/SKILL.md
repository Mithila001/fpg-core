---
name: fpg-lab-experiments
description: Create, extend, or reorganize FPG Lab experiments using a workspace's Core snapshot, lifecycle, and experiment guides.
---

# Develop Lab experiments

For UI changes, start with the shared workspace and [UI standards](../../../fpg-lab/docs/UI_STANDARDS.md), then adapt them to the task. Use concise copy, semantic button roles and the shared room palette; keep route identifiers unchanged.

Read [Lab instructions](../../../fpg-lab/AGENTS.md), its
[development guide](../../../fpg-lab/docs/DEVELOPMENT.md), and the relevant family
in the [Lab catalogue](../../../fpg-lab/docs/EXPERIMENTS.md). Inspect the actual flow and its
callers; do not load unrelated Core implementation or every family document.

Use the [glossary](../../../fpg-lab/GLOSSARY.md) for terminology and the
[development guide](../../../fpg-lab/docs/DEVELOPMENT.md) for ownership.

Identify the research question, inputs, stages and observations needed. Reuse an
existing experiment for a profile variation. Extend its family when execution
belongs there; introduce a new family and document only when behavior warrants it.
Avoid a generic framework or new shared layer for hypothetical future experiments.

Use the owning workspace's Core through supported exports. Use the workspace
launcher for headless commands and tests, and register experiments through
TOML. Keep Core-specific integration in the workspace. Lab owns experiment
policy and orchestration. Trials may hold unproven algorithms until promotion.
For T, follow the [isolation policy](../../../fpg-lab/docs/experiments/t.md):
keep trial code, settings and tests together; write results to Lab data;
reuse shared UI and public Core APIs without introducing reverse dependencies.
Opt in to UI registration and keep headless entry points with the trial. Do not promote a trial without approval.
Reuse applicable input validation, session ownership, queue, snapshot/provenance,
error recording, serialization and visualization patterns. Keep workers independent
of UI elements and configuration drafts separate from immutable saved run snapshots.
Apply the family's stage/failure rules; do not impose P01-specific design on every
new experiment. Register the actual runtime/UI/headless entry points needed.

Update the family document for distinctive purpose, shared flow, boundaries,
configuration, recording and verification; update the map for a new family. Shared
Core contracts belong in Core docs. Leave a focused runnable check for nontrivial
changes and choose bounded verification from the
[policy](../../../docs/development/verification.md). Use isolated output paths, inspect
nested branch failures, and reserve costly real experiments for relevant changes.
Report the experiment behavior, documentation changes and actual verification.

When a significant shared feature changes, synchronize its shared settings and bundled starter inputs, and remove superseded callers and docs.
For T-only changes, maintain the trial's own settings and data instead.
Use the catalogue patterns as adaptable examples, not mandatory lifecycles.
