# Development toolkit

Standard-library Python CLI for inspecting runtime context, Git state, JSON data and Python APIs, and executing focused investigations. Independent of Core and Lab. Run from the repository root using the intended interpreter (for example, on Windows, `fpg-lab/.venv/Scripts/python.exe` instead of `python`).

```sh
python .agents/toolkit/cli.py --help
python .agents/toolkit/cli.py environment
python .agents/toolkit/cli.py repository
python .agents/toolkit/cli.py data path/to/result.json.gz --depth 2
python .agents/toolkit/cli.py data path/to/result.json --pointer /cases/0
python .agents/toolkit/cli.py data path/to/result.json --pointer /cases/0 --value
python .agents/toolkit/cli.py module json --member loads
python .agents/toolkit/cli.py run --code "import sys; print(sys.executable)"
python .agents/toolkit/cli.py --cwd fpg-lab run --module fpg_lab -- --help
python .agents/toolkit/cli.py check --target core src/fpg_core/config.py
python .agents/toolkit/cli.py check --target lab src/fpg_lab/cli/__main__.py
python .agents/toolkit/cli.py check --target v2 workspaces/v2/core/fpg_core/floor_plan_openings/model.py
python .agents/toolkit/cli.py check --target v2 workspaces/v2/experiments/p_series/p03a/configuration.py
python .agents/toolkit/cli.py check --target v3 --mypy-only workspaces/v3/infrastructure/evaluation/engine.py
```

`check` runs Ruff and mypy against the listed Python files using the selected
project's virtual environment and `pyproject.toml`. `core` selects the root
Core; `lab` selects shared Lab code outside workspaces; a workspace ID such as
`v1` or `v2` selects that workspace's Core, experiments and infrastructure.
Workspace IDs are resolved from existing directories containing workspace.toml
and, unless `requires_core = false`, a Core snapshot; future workspaces following this layout need no CLI changes.
The old `v2-core` target remains an alias for `v2`. Paths are relative to the
selected project (Lab for workspace targets). Cross-target files are rejected.
mypy uses the selected workspace root, its Core snapshot when required, and Lab source where applicable, rather than inherited import paths. The report includes interpreter, configuration,
module search path, file count and per-tool status. Use
`--ruff-only` or `--mypy-only` to run one tool. The command does not run pytest;
use `run --module pytest -- ...` for focused runtime checks, for example:

```sh
python .agents/toolkit/cli.py --cwd fpg-lab run --module pytest -- workspaces/v2/experiments/p_series/p03a/tests/test_ma1_special_shapes.py -q
```

On Windows, invoke `cli.py` with the root `.venv/Scripts/python.exe` (or the
appropriate toolkit interpreter); on Linux, use `.venv/bin/python`. `check`
selects the target project's local interpreter itself, so the caller's Python
does not affect analysis.

Use each subcommand's --help for arguments. --cwd precedes the subcommand and is relative to the repository root. File arguments are relative to that working directory. Data supports UTF-8 JSON, gzip, zlib, bzip2 and XZ/LZMA JSON. Compression is selected by suffix or recognized gzip/bzip2/XZ header; use .zlib for zlib. Invalid pointers report the current path and available keys or array length. Schema inspection samples the first few entries per container; increase --limit or navigate using --pointer to inspect more. --value prints at most 8000 characters and may truncate JSON. Avoid printing secrets. JSON files are loaded into memory.

Module inspection imports code in the selected interpreter; imports may have side effects. It does not activate project-specific runtime bootstraps. Use the existing project launcher through run --module when required. The run command executes supplied Python code, inherits stdout/stderr, propagates exit status and applies a timeout (default 60 seconds). It is not a sandbox; follow repository permissions and do not execute unauthorized writes or network actions. No dependency installation, Git mutations or project-specific replay logic is provided.

Inspect actual schemas before assuming fields. Read the real consumer loading path before reconstructing domain objects. On failure, inspect the traceback and retry only after a justified correction. Keep temporary files under .agents/toolkit/scratch/ unless the actual runtime requires a different location; clean those up explicitly.

## Import context and live objects

Repeat --python-path before the subcommand to add directories relative to --cwd, in priority order. The same paths are applied to module inspection and passed to child Python via PYTHONPATH (Python's script directory or current directory can still take precedence in a child). Prefer existing runtime launchers when they do more than configure imports.

```sh
python .agents/toolkit/cli.py --cwd workspace --python-path core module example
python .agents/toolkit/cli.py --cwd workspace --python-path core run --code "import example; print(example.__file__)"
python .agents/toolkit/cli.py run --code "from cli import inspect_object, emit; emit(inspect_object({'items': [1, 2]}))"
```

Import inspect_object and emit from cli inside toolkit-run code to inspect live dictionaries, dataclasses, enums, common collections and objects with instance dictionaries. Output is bounded by depth, per-container item count and a traversal budget; cycles are marked. It is a structural summary, not serialization, and does not enumerate properties or arbitrary slots. Use reusable scratch scripts for repeated probes.

## Smoke checks

Run environment, repository, module json --member loads, and run --code "print(123)" using the intended interpreter. Inspect an existing small JSON file and confirm that an invalid pointer returns a nonzero status. These checks need no generated floor plans or additional packages.

Also check each compressed format using small local fixtures, repeated --python-path with a local module, a missing member, and inspect_object on a cyclic object and a dataclass. Clean up fixtures afterward.
