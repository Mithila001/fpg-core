# FPG Lab

FPG Lab is the research workspace for the official [FPG Core package](../README.md).
It owns experiment orchestration, visualizations, configuration and local output.
Its dependency on Core goes through [public APIs](../docs/API_GUIDE.md).

## Set up and run

From **fpg-lab/**, use Python 3.11 or newer with a Lab virtual environment.
The [Windows](scripts/setup_windows.ps1) and [Ubuntu](scripts/setup_ubuntu.sh)
scripts create it and install the full development environment. To install into
an activated environment manually:

    python -m pip install -e .. -e ".[ui,trials,dev]"
    python -m scripts.verify_fpg_core
    python -m fpg_lab

Use `python -m pip install -e .. -e .` for headless use. Add the `trials` extra
for T01A and T02A search. Use the [experiment catalogue](docs/EXPERIMENTS.md)
for individual entry points. Use `python -m fpg_lab runs <id>` to browse run metadata headlessly.

## Locations

- `src/fpg_lab/foundation/` holds shared UI-independent code and starter inputs.
- `src/fpg_lab/experiments/` holds active and reserved [series](src/fpg_lab/experiments/README.md).
- `src/fpg_lab/ui/` holds the catalogue and shared presentation code.
- `src/fpg_lab/cli/` holds the Lab launcher. Experiment-specific commands live with their experiments.
- [config](config/README.md) covers Lab settings, preserved profiles and local edits.
- `data/` holds generated output. [packages](packages/README.md) holds optional experimental Core snapshots.
- [archive](archive/README.md) holds retired E- and P-series work.

See [architecture](docs/ARCHITECTURE.md) and [development](docs/DEVELOPMENT.md)
for dependency boundaries and verification.
