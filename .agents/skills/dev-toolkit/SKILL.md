---
name: dev-toolkit
description: On-demand diagnostics for Python environments, import errors, JSON or live object structure, module signatures, focused static type checks and repeatable runtime probes in FPG.
---

# Development toolkit

Use `.agents/toolkit/cli.py` from the repository root with the intended Python interpreter. For routine implementation and verification follow [fpg-agent-operations](../fpg-agent-operations/SKILL.md); use this toolkit only when a diagnostic or focused type check adds value.

- `environment`: interpreter, cwd and import paths; `repository`: Git state.
- `data`: bounded JSON/compressed JSON structure; use pointer/depth/limit before printing values. Do not expose secrets.
- `module`: inspect actual API signatures and module paths; importing code can have side effects.
- `run`: focused code, module or reusable scratch script. Use the real workspace launcher for runtime initialization; `--python-path` alone does not bootstrap a workspace.
- `check --target core|lab|v1|v2|v3 FILE...`: focused Ruff and mypy using the target interpreter/config/import paths. File paths are relative to Core or Lab. Use `--mypy-only` after the operations lint gate, or `--ruff-only` when appropriate.

Example:
```bash
python .agents/toolkit/cli.py check --target v3 --mypy-only workspaces/v3/infrastructure/evaluation/engine.py
```

When activating this skill, print `[dev-toolkit] Active` once, not before each command.

Consult [toolkit usage](../../toolkit/README.md) or subcommand `--help` when needed. Verify actual imported paths/contracts; reproduce reported failures in the intended runtime before speculative edits. Use bounded probes, isolate temporary data, and clean scratch files. For runtime tests use the operations runner rather than bypassing the workspace bootstrap. Fix introduced diagnostics, distinguish baseline failures with evidence, and report limitations.
