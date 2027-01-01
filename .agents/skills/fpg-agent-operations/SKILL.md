---
name: fpg-agent-operations
description: Default workflow for FPG Core and Lab implementation, debugging, refactoring and verification. Select the owning scope, use targeted exploration, and run lint-first checks through the project interpreter.
---

# FPG agent operations

Follow root and applicable nested AGENTS.md. Keep this skill manually maintained.

## Scope and exploration

- Core: root, `src/fpg_core`, `tests`, root `.venv`. Shared Lab: `fpg-lab`, `src/fpg_lab`, Lab tests, Lab `.venv`. Workspace: identify v1/v2/v3 and the experiment; use the Lab launcher. Keep Core snapshots and workspaces separate.
- Use native search/read/patch for known files, exact symbols, configs and docs. Batch independent reads. Exclude archives, generated data and unrelated workspaces.
- Use CodeGraph only for unknown call paths or dependency impact. Query one specific symbol/behavior with its owning path; bound results to a few files. Discard cross-workspace noise; if unavailable or imprecise, switch to scoped native search. Do not rebuild routinely or reread complete unchanged source already returned.
- Before changing a function or contract, check its signature, return shape, imports and affected callers. Use native tools for exact references; no MCP is required.

## Execute and verify

From the repository root, use the bundled runner (it selects the correct interpreter and cwd). If working elsewhere, invoke the runner by its resolved absolute path. Use full paths relative to the selected project (Lab for workspace targets); pass pytest flags after `--`.

```bash
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 check workspaces/v3/experiments/t_series/t04a/tests/test_evaluation.py -- -q
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 verify
python .agents/skills/fpg-agent-operations/scripts/ops.py core docs
```

- Use `check` for Python changes: scoped lint first, then focused tests with compact first-failure output. Use `lint` or `test` independently when only that check is needed; use `test` for full diagnostics or regression suites. Run broader checks once at integration/completion, or after relevant changes.
- For changed typed interfaces or uncertain return contracts, use the [development toolkit](../dev-toolkit/SKILL.md) focused type check. Avoid treating compilation or lint as a substitute for behavior tests.
- Scopes: core, lab, v1, v2, v3. Other actions: `preflight` (add `--require mcp` only for MCP integration), `git-status`. Run `--help` for syntax; consult [verification](../../../docs/development/verification.md) for impact-based checks. Do not install dependencies or alter Git configuration automatically.
- Establish an inexpensive focused baseline for substantial changes. Keep shared fixtures immutable and generated data isolated; managed tests use isolated temporary directories. On failure, fix the identified cause before retrying; report missing dependencies or unverified checks. The runner uses command-local Git safe.directory.

## Complete the task

Track the approved plan's outstanding requirements, not a new plan. Check each against actual edits and verification before finishing; green tests do not imply complete scope. Continue unfinished work unless genuinely blocked, and report any blocker precisely. Report actual checks and limitations; do not repeat covered checks or call failures pre-existing without evidence.
