# FPG Lab instructions

Follow the [root instructions](../AGENTS.md), the [Lab experiment skill](../.agents/skills/fpg-lab-experiments/SKILL.md),
and the [development guide](docs/DEVELOPMENT.md). Use the
[experiment catalogue](docs/EXPERIMENTS.md) to locate affected callers.

- Keep Core-specific policy, adapters and payloads inside their workspace. Use
  public APIs of its Core snapshot. Keep Lab foundation, discovery and dashboard
  independent of workspace implementation code.
- Keep experiments, their settings and their tests in the owning workspace.
  Preserve experiment IDs, saved parameter values and existing local data.
- Keep the desktop dashboard and workspace servers on the shared Lab interpreter.
  Run workspace code through the CLI bootstrap. Track computation through
  Lab activity ownership so a workspace switch cannot interrupt it.
- Follow [UI standards](docs/UI_STANDARDS.md). Use the workspace-compatible
  floor-plan canvas for plan geometry and keep experiment UI optional.
- Use focused checks and an isolated data root for generated test results.

## CodeGraph

Prefer CodeGraph MCP for structural exploration, dependency tracing, and impact analysis. Verify details through targeted file reads. The index covers `fpg-lab/`, not the parent Core. Avoid unnecessary reindexing.