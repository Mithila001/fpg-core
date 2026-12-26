# FPG Core

**A configurable Python library for constraint-based residential floor-plan generation and analysis.**

![Version 0.3.0](https://img.shields.io/badge/Version-0.3.0-blue)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)
![License PolyForm Noncommercial](https://img.shields.io/badge/License-PolyForm%20Noncommercial-orange)
![Development status Alpha](https://img.shields.io/badge/Status-Alpha-orange)

FPG Core provides computational tools for generating and evaluating residential floor plans from land boundaries, room requirements and configurable design rules. Rather than selecting from predefined layouts, it combines spatial search, constraint solving and geometric refinement to explore new arrangements.

The library focuses on single-storey, two-dimensional residential layouts on convex land parcels. Its features can be used independently through typed Python APIs, without a web framework, database or user interface.

## Capabilities

| Feature | Purpose |
| --- | --- |
| Land preparation | Calculate buildable boundaries and identify usable building areas. |
| Requirement preprocessing | Prepare room dimensions, relationships and generation requirements. |
| Candidate exploration | Search and evaluate promising room arrangements and circulation patterns. |
| Floor-plan generation | Generate and refine layouts using hard constraints and weighted soft preferences. |
| Geometry post-processing | Repair and simplify room geometry. |
| Door and window placement | Generate openings using configurable placement and access rules. |
| Quality evaluation | Assess geometry, room quality, relationships, walking traffic and natural ventilation. |
| Ventilation analysis | Estimate airflow and room-level ventilation using a pressure-network model. |
| Geometry and quantities | Analyze walls, recesses, voids, walking routes and selected material quantities. |

## Configuration and library design

Core exposes feature-specific configurations, editable default configuration documents and reusable room requirement presets. Consumers can customize room sizes, spatial relationships, solver settings, opening policies and evaluation criteria.

The package provides independent computational features and shared domain contracts. Consumers choose how to combine these features and manage application workflows, storage and presentation.

## Technologies

| Technology | Role |
| --- | --- |
| Python | Typed public APIs and computational logic |
| Optuna | Spatial candidate search and optimization |
| OR-Tools CP-SAT | Constraint-based room placement and opening generation |
| Shapely | Geometric operations, validation and measurements |
| NumPy | Numerical computations for airflow analysis |

## Installation

Requires Python 3.11 or newer. Install a published wheel from [GitHub Releases](https://github.com/Mithila001/fpg-core/releases). For example, once v0.3.0 is published:

```bash
python -m pip install https://github.com/Mithila001/fpg-core/releases/download/v0.3.0/fpg_core-0.3.0-py3-none-any.whl
```

Release downloads follow repository access permissions. Alternatively, install from a repository checkout:

```bash
git clone https://github.com/Mithila001/fpg-core.git
cd fpg-core
python -m pip install .
```

The distribution is named `fpg-core` and the import package is `fpg_core`. Installation does not require FPG Lab. Packages are distributed through GitHub Releases, not a Python package index.

## Documentation

| Guide | Description |
| --- | --- |
| [Consumer API guide](docs/API_GUIDE.md) | Getting started, public APIs and configuration examples |
| [Feature reference](docs/reference/README.md) | Individual operations, inputs and results |
| [Configuration reference](docs/reference/configuration.md) | Configuration fields, types and defaults |
| [Shared contracts](docs/reference/shared_contracts.md) | Domain types and configuration ownership |
| [Documentation index](docs/README.md) | Architecture, algorithms and development guides |
| [Changelog](docs/history/CHANGELOG.md) | Version history and changes |

## FPG Lab

[FPG Lab](fpg-lab/README.md) is a separate research and experimentation application within this repository. It supports algorithm development, configuration trials, visual inspection and evaluation of generated floor plans. Its experimental workspaces can use their own Core snapshots. Lab is not required to install or use FPG Core.

## Scope and limitations

Generated layouts are architectural sketches, not construction drawings. Configurable design rules can support local planning requirements, but the library does not guarantee regulatory approval or structural suitability. Ventilation and quantity calculations are estimates.

## License

The current source is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE). Personal and other permitted noncommercial uses are allowed; commercial use outside the license's permitted purposes requires separate permission. Previously released versions retain their original license.
