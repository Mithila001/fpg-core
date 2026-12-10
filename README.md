# FPG Core

**A reusable Python library for constraint-based residential floor-plan generation.**

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)
![License MIT](https://img.shields.io/badge/License-MIT-green)
![Development status Alpha](https://img.shields.io/badge/Status-Alpha-orange)

FPG Core generates residential floor-plan layouts by combining spatial search,
constraint solving, geometric refinement and quality evaluation. Instead of
selecting from predefined layouts, it works with land boundaries, room
requirements and configurable design rules to explore and generate new plans.

The project contains two independent parts: **FPG Core**, the installable
algorithm library, and [**FPG Lab**](#fpg-lab), a local application for
experimenting with the library.

## FPG Core

### Generated floor plans

| Floor plan 1 | Floor plan 2 |
| :---: | :---: |
| *Image placeholder* | *Image placeholder* |

<!-- Replace the two placeholder cells with images, for example
     docs/assets/floor-plan-01.png and docs/assets/floor-plan-02.png. -->

Core currently focuses on single-storey, two-dimensional residential layouts on
convex land parcels. Its features cover land preparation, room specification,
candidate exploration, constraint-based room placement, geometry repair,
door and window placement, and final quality evaluation.

The generated plans are architectural sketches, not construction drawings.
Configured setback and design rules can support local planning requirements,
but generation does not guarantee regulatory approval or structural suitability.

### How it works

The generation approach combines **Optuna** for exploring room placement hints,
**OR-Tools CP-SAT** for solving geometric and relational constraints, and
**Shapely** for geometric operations and measurements.

Core exposes independent features rather than a fixed end-to-end generator.
The following diagrams show how a consumer can compose them, using FPG Lab's
P02A experiment as the orchestration example. Land preparation is an optional
upstream step; P02A itself starts from a floor-plan request.

#### 1. Candidate exploration and acceptance

```text
Land preparation (if needed) -> Floor-plan preprocessing
                                           |
                                           v
  +-----------------------------> Optuna proposes hints
  |                                        |
  |                              Circulation + validation
  |                                |                 |
  |                              usable           rejected
  |                                v                 v
  |                         Candidate scoring    Unusable (0)
  |                                |                 |
  |                                +--------+--------+
  |                                         v
  |                              Record trial in Optuna
  |                                         |
  |                          Usable, untried and meets target?
  |                              | No                 | Yes
  |                              |                    v
  |                              |           Generation attempts
  |                              |                    |
  |                              |             Ideal plan found?
  |                              |                | No    | Yes
  |                              |                |       +--> Return best
  |                              +--------+-------+
  |                                       v
  +---------- Yes -------- Trials and time remain?
                                          | No
                                          v
               If time remains, try the best untried
                  usable candidate as a fallback
                                          |
                                          v
                  Return best eligible plan, or no plan
```

Optuna receives the candidate score, not the final floor-plan score.
Candidate scoring evaluates zone suitability, exterior clearance, spatial
occupancy, circulation quality and functional group purity. Rejected candidates
can provide a zero-score observation but cannot be selected for generation;
unexpected evaluation failures are recorded separately.

#### 2. Generation attempts and final scoring

For each accepted candidate, the consumer can make multiple independent
generation attempts using different solver seeds.

```text
  +---------------> Initial CP-SAT solve (candidate hints)
  |                                 |
  |                                 v
  |                   Refinement rounds left? <----------+
  |                        | No        | Yes             |
  |                        |           v                 |
  |                        |      Refine previous plan --+
  |                        v
  |                  Geometry post-processing
  |                        |
  |                  Door and window generation
  |                        |
  |                        v
  |                  Critical evaluation ------ Fail ------+
  |                        | Pass                          |
  |                        v                               |
  |                  Functional evaluation                 |
  |                        |                               |
  |                  Update best plan if improved          |
  |                        |                               |
  |                  Ideal score reached? -- Yes --> Stop  |
  |                        | No                            |
  |                        +-------------------------------+
  |                        v
  +------ Yes ---- Attempts and time remain?
                           | No
                           v
               Resume search or finish fallback
```

Critical evaluation checks geometry integrity, enclosed voids and inward
recesses. Only plans passing the critical checks can become the best result.
Functional evaluation considers room size consistency, relationships,
walking traffic, living-room balance and bedroom quality.

A failed generation stage ends that attempt; another attempt may start if the
budget allows. The overall deadline applies throughout both loops. Reaching
the ideal final score stops the search early; otherwise the consumer retains
the best eligible plan found, or reports that no acceptable plan was found.

| Stage | Purpose |
| --- | --- |
| Land preparation | Apply configured setbacks and find a usable, road-aligned rectangular area within the buildable parcel. |
| Preprocessing | Normalize room requirements, dimensions and relationships; prepare the exact candidate grid and potential hallways. |
| Candidate exploration | Search promising room placement hints, resolve intended circulation and score approximate spatial arrangements before solving. |
| Constraint solving | Place rooms while enforcing hard constraints and optimizing weighted soft preferences. Refine existing layouts when needed. |
| Post-processing | Repair and simplify geometry while protecting important constraints and room identities. |
| Opening generation | Place doors and windows with configurable access, entrance and placement policies. |
| Final scoring | Evaluate geometry, room quality, relationships and walking traffic; distinguish critical requirements from quality preferences. |

See the [generation pipeline](docs/architecture/pipeline.md) for the data flow,
feature hand-offs and consumer orchestration model, and the
[P02A experiment guide](fpg-lab/docs/experiments/p02.md) for the specific
search, attempt and stopping policies.

### Library architecture and public APIs

```text
Consumer application          FPG Lab
        |                        |
        +-----------+------------+
                    |
             Public Python APIs
                    |
                 FPG Core
              /           \
    Domain contracts     Algorithm features
```

Core is independent of any web framework, database, user interface or job
management system. It exposes typed Python APIs rather than HTTP endpoints.

- **Feature APIs** are available through `fpg_core.<feature>`. Each feature
  provides its supported operations, configurations, inputs and results.
- **Shared domain contracts** are available through `fpg_core.domain`.
  They define geometry, room identities, candidate maps, generation
  specifications, floor plans and other data exchanged between features.
- **Consumers** own orchestration, application configuration, storage,
  progress reporting and presentation.

Most features return a structured execution result, with optional detailed
diagnostics in debug mode. Candidate scoring returns its scoring result
directly. Shared contracts keep feature hand-offs consistent without requiring
consumers to depend on private implementation modules.

| Public feature | Entry point |
| --- | --- |
| Buildable land | `calculate_buildable_land()` |
| Usable land | `find_usable_land()` |
| Preprocessing | `prepare_generation_input()` |
| Candidate search | `search_candidates()` |
| Candidate circulation | `refine_candidate_circulation()` |
| Candidate scoring | `evaluate_candidate()` |
| Floor-plan solver | `generate_floor_plan()` |
| Post-processing | `post_process_floor_plan()` |
| Openings | `generate_openings()` |
| Geometry analysis | Reusable geometry and walking navigation operations |
| Final scoring | `score_floor_plan()` |

The [consumer API guide](docs/API_GUIDE.md), [feature reference](docs/reference/README.md)
and [shared domain contracts](docs/reference/shared_contracts.md) document
the supported APIs, settings, units, failure handling and usage examples.

### Installation

Requires **Python 3.11 or newer**. Use a virtual environment in your consumer
project and install Core into that environment.

Clone the repository and check out the branch or release you intend to use:

```bash
git clone https://github.com/Mithila001/fpg-core.git
cd fpg-core
python -m pip install .
```

If you already have a checkout, you can install it from your consumer project's
environment using its local path:

```bash
python -m pip install /path/to/fpg-core
```

A built wheel can also be installed with pip. For local Core development, use
`python -m pip install -e ".[dev]"` from the repository root instead.

The distribution is named `fpg-core` and the Python import package is
`fpg_core`. Installing Core does **not** install FPG Lab, NiceGUI, Lab's
database dependencies or experiment data. A public package-index release is not
assumed by these instructions.

### Quick example

The solver can be called directly with a prepared generation specification.
This small example demonstrates the public feature API and shared domain types
without requiring FPG Lab, candidate search or a server.

```python
from fpg_core.domain import (
    FloorPlanGenerationSpec,
    FloorSpec,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)
from fpg_core.floor_plan_solver import (
    INITIAL_GENERATION_PROFILE,
    FloorPlanSolveRequest,
    RoomPlacementHint,
    generate_floor_plan,
)

specification = FloorPlanGenerationSpec(
    floor=FloorSpec(width=40, length=20),
    rooms=(
        RoomSpec(RoomId("living"), RoomType.LIVING_ROOM, "Living",
                 RoomSizeSpec(5, 20, 40, 400)),
        RoomSpec(RoomId("kitchen"), RoomType.KITCHEN, "Kitchen",
                 RoomSizeSpec(5, 15, 40, 200)),
        RoomSpec(RoomId("hallway"), RoomType.HALLWAY, "Hallway",
                 RoomSizeSpec(5, 10, 20, 200)),
    ),
    room_relations=(),
)

execution = generate_floor_plan(
    FloorPlanSolveRequest(
        specification=specification,
        config=INITIAL_GENERATION_PROFILE,
        candidate_hints=(RoomPlacementHint(RoomId("living"), 20, 10),),
    )
)

if execution.result.solved:
    floor_plan = execution.result.floor_plan
    print(floor_plan)
else:
    print(execution.result.status, execution.result.message)
```

This example uses a prepared specification and produces an initial layout if
the solver succeeds. It does not run the complete generation pipeline or add
doors and windows. In this project, 10 project units represent one metre;
areas are measured in square project units. Consumers are responsible for
consistent units and appropriate configuration.

For additional examples, see the [consumer guide](docs/API_GUIDE.md) and the
[solver reference](docs/reference/floor_plan_solver.md).

---

## FPG Lab

FPG Lab is a separate local research and experimentation application built with
NiceGUI. It provides a visual environment for testing Core's algorithms,
adjusting configuration, comparing results and investigating generation
failures without building a consumer application.

| Experiment workspace | Configuration and templates |
| :---: | :---: |
| *Screenshot placeholder 1* | *Screenshot placeholder 2* |
| **Candidate exploration** | **Floor-plan results and scoring** |
| *Screenshot placeholder 3* | *Screenshot placeholder 4* |

<!-- Replace the four placeholder cells with Lab screenshots, for example
     docs/assets/lab-01.png through docs/assets/lab-04.png. -->

### What Lab provides

- Editable system configuration profiles and reusable floor-plan request templates.
- Individual experiments for traffic analysis, solver testing, room size analysis,
  opening generation and scoring inspection.
- Integrated candidate search, iterative generation and full floor-plan generation
  experiments.
- Visual result inspection, stage-by-stage diagnostics, replay and saved
  experiment records where supported by the experiment.
- Headless experiment execution, portable plan exports and SQLite-backed
  configuration and run management.

| Experiment family | Focus |
| --- | --- |
| E01 | Walking routes and traffic analysis |
| E02 | Solver results, opening generation and final scoring inspection |
| E03 | Room size and proportionality analysis |
| P01 | Candidate search and iterative floor-plan generation |
| P02 | Complete floor-plan generation with bounded search, generation attempts and best-result selection |

The [experiment catalogue](fpg-lab/docs/EXPERIMENTS.md) explains each active
experiment. The [P02A guide](fpg-lab/docs/experiments/p02.md) describes the full
generation experiment and its acceptance and fallback behavior.

### Run FPG Lab

Lab requires a repository checkout and Python 3.11 or newer. It uses a separate
virtual environment and installs Core from the same checkout. The setup scripts
create the environment, install dependencies, preserve an existing `.env`,
verify Core and migrate and seed the configured SQLite database.

**Windows (PowerShell)**

```powershell
cd fpg-lab
powershell -ExecutionPolicy Bypass -File scripts/setup_windows.ps1
.\.venv\Scripts\python.exe run_lab.py
```

**Ubuntu**

```bash
cd fpg-lab
bash scripts/setup_ubuntu.sh
.venv/bin/python run_lab.py
```

Open **http://127.0.0.1:8080** in your browser. Use the experiment index,
**System configurations** and **Templates** to prepare and run experiments.

### Database maintenance and headless execution

Use the Lab environment from the `fpg-lab/` directory. For an existing
database, stop Lab and headless runs, back up the database, and review the
migration dry run before applying an upgrade.

```bash
python -m scripts.lab_db migrate --dry-run --json
python -m scripts.lab_db migrate --json
python -m scripts.lab_db profiles validate --all --json
```

To discover headless experiment options:

```bash
python -m scripts.run_experiment --help
```

Here, `python` refers to Lab's virtual-environment interpreter. Use isolated
databases for experiments that should not affect saved profiles or run history.
Keep configuration snapshots with experiment results so later profile changes do
not alter the meaning of historical runs.

See the [Lab setup guide](fpg-lab/README.md), [Lab development guide](fpg-lab/docs/DEVELOPMENT.md)
and [Lab architecture](fpg-lab/docs/ARCHITECTURE.md) for database commands,
migration details, configuration ownership and experiment workflows.

---

## Documentation and development

| Guide | What it covers |
| --- | --- |
| [Documentation index](docs/README.md) | Entry point for Core documentation |
| [Consumer API guide](docs/API_GUIDE.md) | Installation, shared conventions and integration |
| [Feature reference](docs/reference/README.md) | Public APIs, configurations, outputs and examples |
| [Shared contracts](docs/reference/shared_contracts.md) | Canonical domain types |
| [Generation pipeline](docs/architecture/pipeline.md) | Algorithm stages and consumer orchestration |
| [Architecture and contracts](docs/architecture/contracts.md) | Package boundaries and data ownership |
| [Algorithm explanations](docs/README.md#understand-the-algorithms) | Internal behavior and design decisions |
| [Development setup](docs/development/setup.md) | Core development environment and editor setup |
| [Verification](docs/development/verification.md) | Tests, static checks and distribution verification |
| [Changelog](docs/history/CHANGELOG.md) | Changes and migration requirements |

Core development and verification can run independently of Lab.

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check src tests tools
python -m mypy src/fpg_core
```

The source tree lives in `src/fpg_core/`, with Core tests in `tests/` and
the separate Lab application under `fpg-lab/`. See the development guides for
environment-specific commands and additional checks.

## License

Licensed under the [MIT License](LICENSE).
