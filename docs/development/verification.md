# Development and verification

Core uses the root `.venv`; Lab uses `fpg-lab/.venv`, containing both local packages.
See the [setup tutorial](../../README.md). Commands below use `python` to mean the
appropriate environment's interpreter; activation is optional.

## Select checks by impact

| Change | Verification |
| --- | --- |
| Documentation | Links/placement, affected contract coverage, changed runnable examples |
| Core internal behavior | Focused feature/flow tests and applicable static checks |
| Public behavior used by Lab | Core checks, affected Lab caller review, cheap integration verifier, relevant Lab regression tests |
| Lab code | Relevant Lab tests, lint, and type checks |
| Solver/search quality or pipeline behavior | Bounded representative experiment when the result is needed |

A Core change does not automatically require Lab's full suite or research runs.
Inspect the affected public contract before deciding consumer impact. Lint/import
checks, automated orchestration tests, and real experiments are different checks.

## Agent operations runner

From the repository root (or using the absolute script path from another directory):

```bash
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 check workspaces/v3/experiments/t_series/t04a/tests/test_evaluation.py -- -q
python .agents/skills/fpg-agent-operations/scripts/ops.py v3 verify
python .agents/skills/fpg-agent-operations/scripts/ops.py core docs
```

`check` runs lint before the selected tests, stops if lint fails, and defaults to
first-failure short test diagnostics. Pass test paths before `--` (relative to
Core or Lab as applicable), pytest options after it. `lint` and `test` remain
independent actions; use `test` for unrestricted regression diagnostics. Workspace
lint checks the selected workspace outside its Core snapshot and docs; `lab lint`
retains the aggregate Lab lint scope. Test, verify and docs checks are distinct.
For targeted type checks use the [development toolkit](../../.agents/toolkit/README.md).

## Core commands

From the repository root:

```bash
python tools/check_docs.py
python tools/generate_public_api_manifest.py --check
python tools/generate_configuration_reference.py --check
python -m pytest
python -m ruff check src tests tools
python -m mypy src/fpg_core
python -m build
python tools/check_distribution.py
```

Root pytest discovery targets `tests/` only. Architecture and contract tests protect
feature boundaries, public exports, documentation coverage, execution contracts,
and metadata. The ten public feature examples execute with their documented
prerequisites as regression checks. They do not require Lab's dependencies. Focused public-API flows are
in `tests/flows/`: land, candidates, and final plan processing. Use fixed seeds,
small trial counts, bounded solver times, and one worker when deterministic checks
matter. A passing inventory test does not prove documentation semantics.

`python -m build` builds a source archive and then a wheel from it. The distribution
checker inspects both archives and dependency metadata. To verify an installed
wheel, create a fresh environment outside package source, install the wheel and
its runtime dependencies, and run a public import/example. Confirm Lab, NiceGUI,
and Plotly are absent. Do not install Core dev extras for this consumer check.

## Lab commands

From `fpg-lab/`, with its interpreter:

```bash
python -m scripts.verify_fpg_core
python -m pytest
python -m fpg_lab workspace v1 test
python -m fpg_lab workspace v2 test
python -m fpg_lab workspace v3 verify
python -m fpg_lab workspace v3 test workspaces/v3/experiments/t_series/t04a/tests
python -m ruff check --select F821,F822,F823 src/fpg_lab scripts tests workspaces --exclude core --exclude docs
```

The verifier checks each Core-backed workspace's own Core path, public imports
and relevant configuration mappings without executing an experiment. A
Core-independent workspace runs its own independent verifier through the fresh
workspace process. Use focused tests
for behavior changes and the relevant [Lab guide](../../fpg-lab/docs/EXPERIMENTS.md)
when a manual run is in scope. Keep manual outputs under Lab's data directory
or in an explicit temporary location.

Core CI runs independently. The Lab verifier, undefined-name lint, and workspace
tests remain available as local checks; this repository does not run them
automatically in GitHub Actions.
