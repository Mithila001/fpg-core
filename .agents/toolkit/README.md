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
```

Use each subcommand's --help for arguments. --cwd precedes the subcommand and is relative to the repository root. File arguments are relative to that working directory. Data supports UTF-8 JSON and gzip JSON, not arbitrary binary formats. Schema inspection samples the first few entries per container; increase --limit or navigate using --pointer to inspect more. --value prints at most 8000 characters and may truncate JSON. Avoid printing secrets. JSON files are loaded into memory.

Module inspection imports code in the selected interpreter; imports may have side effects. It does not activate project-specific runtime bootstraps. Use the existing project launcher through run --module when required. The run command executes supplied Python code, inherits stdout/stderr, propagates exit status and applies a timeout (default 60 seconds). It is not a sandbox; follow repository permissions and do not execute unauthorized writes or network actions. No dependency installation, Git mutations or project-specific replay logic is provided.

Inspect actual schemas before assuming fields. Read the real consumer loading path before reconstructing domain objects. On failure, inspect the traceback and retry only after a justified correction. Keep temporary files under .agents/toolkit/scratch/ unless the actual runtime requires a different location; clean those up explicitly.

## Smoke checks

Run environment, repository, module json --member loads, and run --code "print(123)" using the intended interpreter. Inspect an existing small JSON file and confirm that an invalid pointer returns a nonzero status. These checks need no generated floor plans or additional packages.
