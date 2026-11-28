# FPG Core and Lab

`fpg-core` is a reusable Python library for single-storey residential floor-plan
generation: land preparation, candidate search, constraint solving, geometry
refinement, openings, and scoring. It targets 2D residential layouts on convex
parcels; it does not produce construction drawings or regulatory approval.

**FPG Lab** is the experimental application in this repository. It uses this
checkout's public Core APIs to run, save, and inspect experiments through NiceGUI
or Python scripts. Core works independently of Lab. Installing or distributing
Core does not include Lab or its UI/database dependencies.

```text
src/fpg_core/    Core library
tests/          Core checks and small integration flows
docs/           Public Core documentation and development guidance
tools/          Documentation and API checks
fpg-lab/        Experimental application, tests, seeds, and documentation
.agents/skills/ Repository-local coding workflows
```

## Getting started

Use Python 3.11 or newer. From a checkout, install Core with `python -m pip install .`.

```python
from fpg_core.floor_plan_solver import build_default_profiles

profiles = build_default_profiles()
print(profiles.initial)
```

The [consumer guide](docs/API_GUIDE.md) explains integration and provides reusable fixtures. The [reference](docs/reference/README.md) documents each feature. For development environments and editor setup, see [development setup](docs/development/setup.md). Lab has its own environment; follow [Lab's README](fpg-lab/README.md).

The [documentation index](docs/README.md) leads to architecture, algorithms, verification and the changelog. [Agent instructions](AGENTS.md) describe repository conventions.
