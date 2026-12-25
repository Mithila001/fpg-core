---
name: dev-toolkit
description: Investigate Python environments, import or runtime errors, unfamiliar JSON data, module APIs and signatures, focused Python execution, and repository state using the existing development toolkit.
---

# Development toolkit

Use `.agents/toolkit/cli.py` from the repository root with the intended Python interpreter. Choose `environment` for interpreter, working directory and import paths; `repository` for Git state; `data` for JSON or supported compressed JSON structure; `module` for imported APIs and signatures; and `run` for focused code, modules or scripts. Consult `.agents/toolkit/README.md` and subcommand `--help` for options. Use a simpler native command when sufficient.

**When activating this skill, print `[dev-toolkit] Active`
once in the terminal before using its capabilities.
Do not repeat the marker for subsequent commands.**

## Execution safeguards

Before debugging or editing, identify the intended implementation and its runtime entry point. Verify the actual interpreter and imported module file paths using that runtime, not just source filenames or import-path assumptions. Confirm that the files to edit belong to the requested implementation.

For bug fixes, reproduce the reported failure in the intended runtime before changing production code. If reproduction is blocked, investigate the execution context or report the blocker. Do not substitute another implementation or apply speculative fixes. Verify the correction against the original failing case and a relevant successful case.

Inspect actual structures before assuming keys, attributes or schemas. Start with compact schema output, then use `--pointer`, `--limit`, `--depth` or bounded `--value` as needed; avoid exposing secrets. For import errors, verify the interpreter and working directory. Module inspection imports code and can have side effects; it does not activate project-specific runtime bootstraps, so use the existing launcher where needed.

Execute the investigation and inspect its results. On failure, read the actual exception and make a justified correction before retrying. Respect repository permissions, avoid new dependencies, and keep temporary files in `.agents/toolkit/scratch/` unless the runtime requires otherwise; clean them up.

Use repeatable `--python-path` options before `module` or `run` when additional import directories are needed; verify the resolved module file. Prefer the actual project launcher for runtime initialization. For live Python objects inside toolkit-run code, use `from cli import inspect_object, emit` and `emit(inspect_object(obj))` before assuming fields. Reuse a scratch script for repeated probes rather than rebuilding long inline commands. Start searches in the affected area and expand only when needed.
