# FPG Lab

FPG Lab is a local research application for [FPG Core](../README.md). V1 runs
MA1, MA2, T01A, T02A and T03A. V2 runs P03A, a baseline copy of MA2. Each
workspace has its own Core source, integrations and experiments. The Lab
dashboard opens them in the same browser using one workspace server at a time.

## Start Lab

In PowerShell, from the repository root:

```powershell
cd fpg-lab
.\.venv\Scripts\python.exe -m fpg_lab
```

On Linux, run `.venv/bin/python -m fpg_lab` from `fpg-lab/`. Open the URL
printed in the terminal. The default is <http://127.0.0.1:8080/>. Open an
experiment and use **FPG Lab** in its header
to return to the dashboard. When a run is active, finish or cancel it before
opening an experiment in another workspace.

Use the existing Lab environment if it has the dependencies. For first-time
setup, use [Windows](scripts/setup_windows.ps1) or [Ubuntu](scripts/setup_ubuntu.sh).
The setup scripts provision one Lab environment with the official Core
dependency, shared libraries and Lab. Both workspace snapshots load from
source when their processes start.

## Run from a terminal

From `fpg-lab/` with its environment active:

```text
python -m fpg_lab list
python -m fpg_lab run v2/p03a --help
python -m fpg_lab runs v1/ma2
python -m scripts.verify_fpg_core
```

See the [experiment guides](docs/EXPERIMENTS.md) for concrete commands,
[configuration](config/README.md) for local state and legacy imports, and
[development](docs/DEVELOPMENT.md) for architecture, testing and workspace creation.
