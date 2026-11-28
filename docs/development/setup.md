# Development setup

## Develop Core

Use Python 3.11+. From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check src tests tools
.\.venv\Scripts\python.exe -m mypy src/fpg_core
```

On Ubuntu, install Python and its venv support, then:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/python -m ruff check src tests tools
.venv/bin/python -m mypy src/fpg_core
```

Core is a library; call its supported feature functions from your application:

```python
from fpg_core.floor_plan_solver import build_default_profiles

profiles = build_default_profiles()
print(profiles.initial)
```

For installation in a consumer environment, omit the development extras:
`python -m pip install .` from a checkout, or install a built wheel. Start with the
[consumer API guide](../API_GUIDE.md) and [feature documentation](../reference/README.md)
for complete inputs, outputs, configuration, and examples.

## VS Code interpreters

Open [fpg.code-workspace](../../fpg.code-workspace) with **File > Open Workspace from
File** to work on Core and Lab together. Each workspace folder defaults to its own
`.venv`, so Pylance can resolve Lab dependencies while Core stays independent.
Opening only the repository root gives Pylance one interpreter for both projects;
automatic terminal activation does not change that limitation.

If VS Code has already remembered a different interpreter, open a Python file in
each workspace folder and run **Python: Select Interpreter**. Select the root
`.venv/Scripts/python.exe` for Core and `fpg-lab/.venv/Scripts/python.exe` for Lab
(on Ubuntu, use each environment's `bin/python`). Then run **Developer: Reload
Window**. The workspace default applies to initial selection; it does not override
an interpreter already selected in VS Code.

For Lab alone, opening `fpg-lab/` as the VS Code folder and selecting its `.venv`
also works. No dependency reinstall is needed when imports already succeed using
the appropriate environment's Python.

