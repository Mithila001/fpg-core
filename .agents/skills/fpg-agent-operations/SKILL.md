---
name: fpg-agent-operations
description: Use by default for FPG Core and Lab code exploration, implementation, debugging, refactoring and verification. Select the owning workspace, interpreter and appropriate native, CodeGraph or Serena tools; avoid repeated environment failures and irrelevant source retrieval.
---

# FPG agent operations

Follow root and applicable nested AGENTS.md files. Keep this skill manually maintained; do not rewrite it during routine tasks.

## Select scope first

- Core: repository root, src/fpg_core, tests, root .venv.
- Lab shared code: fpg-lab, src/fpg_lab, Lab tests, fpg-lab/.venv.
- Lab workspace: identify v1, v2 or v3 and the owning experiment before searching. Use the Lab interpreter and workspace CLI bootstrap. Do not mix workspace implementations or Core snapshots.
- Exclude archive, generated data and unrelated workspaces from routine exploration. Expand scope only for a concrete dependency or requested historical comparison.

## Choose tools

- Native search/read/patch: known files, exact strings, configuration, documentation and straightforward edits. Batch independent reads; read only missing or changed sections.
- CodeGraph: unknown call paths, dependencies and impact analysis. Query a named symbol or narrow behavior with its owning workspace path. Use the smallest supported result scope. A projectPath is not proof of a subtree filter: discard unrelated results and switch to path-scoped native search if needed. Do not repeat broad exploration or reread complete source already returned. Verify incomplete or ambiguous details with targeted reads. Do not rebuild the index routinely.
- Serena: precise symbol lookup, references, reference-aware rename and structural edits when useful. Use the available symbolic tools or REPL, following its actual tool schema. Do not activate an already active project or initialize Serena merely because it is available.
- Neither MCP is mandatory. Do not use both to rediscover the same information. If unavailable, use native tools.

Example: trace callers of monitor_view in workspaces/v3/experiments/t_series/t04a rather than exploring all experiment lifecycle code across Lab.

## Execute and verify

Prefer the bundled runner for routine checks. From the repository root, use any available Python 3 interpreter to launch it; it selects the project interpreter itself.

```bash
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 preflight --require mcp
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 test workspaces/v3/experiments/t_series/t04a/tests
python .agents/skills/fpg-agent-operations/scripts/ops.py core docs
```

Omit `--require mcp` unless real MCP integration is in scope. Scopes: `core`, `lab`, `v1`, `v2`, `v3`. Actions: `preflight`, `test`, `verify` (Lab only), `docs` (root checks), `lint`, `git-status`. Pass pytest options after `--` for test actions. Use targeted native commands for checks not covered by the runner. Do not install dependencies or change Git configuration automatically.

- Resolve the repository root once. Use explicit working directories and the owning virtual environment's Python executable (Windows: .venv/Scripts/python.exe; POSIX: .venv/bin/python). Do not rely on bare python, pytest or RTK wrappers to select an interpreter.
- For workspace tests, prefer the documented Lab CLI runner from fpg-lab with its interpreter: python -m fpg_lab workspace v3 test workspaces/v3/experiments/t_series/t04a/tests (substitute the actual workspace and test target). Consult docs/development/verification.md for supported checks.
- Check interpreter and required dependencies before running tests. If a dependency is absent, report it; do not silently install packages or claim a real integration check passed using a test double.
- On Git dubious ownership, verify the repository path and use a command-local git -c safe.directory="<absolute repository path>" option where permitted. Never disable ownership checks globally.
- On environment failure, correct the identified cause before retrying. Do not cycle through guessed paths or interpreters.
- Establish a focused baseline before substantial changes when inexpensive. Keep shared fixtures immutable; copy inputs to temporary storage and isolate generated data.
- Managed tests use isolated, repository-local temporary directories and disable pytest caching by default. Do not supply a custom basetemp unless needed.
- Do not repeat checks already covered by a successful broader verification run unless relevant files changed or additional diagnostic evidence is required.
- Run focused checks proportional to impact and required root completion checks. Report actual results and unverified gaps; do not label failures pre-existing without evidence.
