---
name: dev-toolkit
description: Investigate Python environments, import or runtime errors, unfamiliar JSON data, module APIs and signatures, focused Python execution, and repository state using the existing development toolkit.
---

# Development toolkit

Use `.agents/toolkit/cli.py` from the repository root with the intended Python interpreter. Choose `environment` for interpreter, working directory and import paths; `repository` for Git state; `data` for JSON or supported compressed JSON structure; `module` for imported APIs and signatures; and `run` for focused code, modules or scripts. Consult `.agents/toolkit/README.md` and subcommand `--help` for options. Use a simpler native command when sufficient.

For Python changes, resolve the intended implementation before checking. Use
`check --target core` for Main Core, `--target lab` for shared Lab code,
and the workspace ID (e.g. `--target v1` or `--target v2`) for a workspace's
Core, experiments and infrastructure. Future workspaces with the same layout
are supported without new target definitions. Pass changed files relative to
the selected project (Lab for workspace targets). The command selects the
interpreter, configuration and mypy module search path, rejects cross-target
files, and reports per-tool status. It runs both tools by default; use
`--ruff-only` or `--mypy-only` for a focused pass. Do not infer workspace
type resolution from editor paths. For changes spanning targets, check each
context separately.

Use this verification sequence for code changes:

1. Confirm the target implementation and runtime entry point with
   `environment`, `module`, or a focused `run` probe when import resolution is
   relevant.
2. Run `check` on changed Python files and fix issues introduced by the change.
   Keep unrelated baseline diagnostics separate and report them.
3. Use `run --module pytest -- ...` for focused runtime behavior that static
   checks cannot establish. Do not run broad suites automatically.
4. Report the exact target, checks run, outcomes, and any baseline or coverage
   limitations.

**When activating this skill, print `[dev-toolkit] Active`
once in the terminal before using its capabilities.
Do not repeat the marker for subsequent commands.**

## Execution safeguards

Before debugging or editing, identify the intended implementation and its runtime entry point. Verify the actual interpreter and imported module file paths using that runtime, not just source filenames or import-path assumptions. Confirm that the files to edit belong to the requested implementation.

For bug fixes, reproduce the reported failure in the intended runtime before changing production code. If reproduction is blocked, investigate the execution context or report the blocker. Do not substitute another implementation or apply speculative fixes. Verify the correction against the original failing case and a relevant successful case.

Inspect actual structures before assuming keys, attributes or schemas. Start with compact schema output, then use `--pointer`, `--limit`, `--depth` or bounded `--value` as needed; avoid exposing secrets. For import errors, verify the interpreter and working directory. Module inspection imports code and can have side effects; it does not activate project-specific runtime bootstraps, so use the existing launcher where needed.

Execute the investigation and inspect its results. On failure, read the actual exception and make a justified correction before retrying. Respect repository permissions, avoid new dependencies, and keep temporary files in `.agents/toolkit/scratch/` unless the runtime requires otherwise; clean them up.

Use repeatable `--python-path` options before `module` or `run` when additional import directories are needed; verify the resolved module file. Prefer the actual project launcher for runtime initialization. For live Python objects inside toolkit-run code, use `from cli import inspect_object, emit` and `emit(inspect_object(obj))` before assuming fields. Reuse a scratch script for repeated probes rather than rebuilding long inline commands. Start searches in the affected area and expand only when needed.
