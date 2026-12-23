# Evidence for the MA1 solver investigation

These notes describe a historical investigation. Phase 1 removed the generated
result and verification files while keeping the methodology and reproduction inputs.

This folder accompanies [the research report](../solver_optimization_research.md). It preserves observations, not an optimized implementation or a recommended benchmark suite. The local coding agent may use, adapt or disregard it inside its permitted disposable workspace.

## Contents and provenance

- results.json: all seven initial probes, the one refinement, downstream outcomes, configuration/argument records, construction counts, incumbent trajectories, model fingerprints, selected search-log lines and contract-test selection.
- [probe_ma1.py](probe_ma1.py): the exact instrumented probe used to obtain the results. It calls unchanged project code through MA1's effective configuration and custom registry. It does not modify production source.

Source commit: `5a1890bdb8a90d78ca018c943446d693ea932246`, branch `feature-a`; review date 2026-12-15. Dependencies were installed into a separate temporary directory rather than changing project dependency files. The environment is recorded with every result. The user's actual environment and saved active profiles were unavailable.

The probe uses private model-builder APIs for observation and is not a supported product interface. It was executed on Linux; its `resource` high-water-memory measurement is Linux/macOS-specific, so Windows users should adapt resource measurement in their experimental copy or use Linux. A new exception can prevent a result file from being written; preserve process exit status/console output rather than treating a missing result as a success. Its optional downstream branch should be hardened before broader use: it checks for a retained post-process plan rather than explicitly requiring a successful post-process status. Both downstream runs recorded here returned successful post-processing, so that limitation did not affect these observations.

## What the observations include

Real MA1 profile compilation, preprocessing, effective solver profiles, custom constraints, unchanged model construction, and native CP-SAT search. The selected cases use two fixed hallways. Each child process was restricted to two logical CPU affinity slots. Initial worker count and time limit were deliberately overridden for the probe. Refinement uses A, the same requested worker count, and its existing 2-second budget. Openings retain their own configuration.

Search logging and an incumbent callback were added. Construction tracing observes changes in model size after each rule, preserving construction order. No constraint or objective was removed. The output includes failed attempts and downstream failures.

Excluded: GUI server, `flow.execute`, ordinary growing-run storage, retry orchestration, and RL. Existing MA1 imports still load NiceGUI. There is no 2 GB memory limit, full-VM memory measurement, simulated Ryzen performance, or claim that two CPU affinity slots reproduce a two-vCPU VM.

`snapshot_hash` covers the snapshot before experimental overrides. `effective_initial_profile` records the actual initial profile, and the script/arguments define refinement and instrumentation settings. The probe file SHA-256 is recorded at the top of the JSON. `model_text_sha256` is version-dependent diagnostic provenance, not a semantic-equivalence proof.

Full transient snapshots, plans and logs were used during investigation but are not copied into this documentation folder; their reproducible inputs and selected observations are preserved here. Search-log hashes identify the original transient logs. The checked-in configuration, source commit and command arguments are sufficient to reconstruct the cases, but wall-clock-limited parallel solving need not reproduce identical layouts or timings.

## Reproducing a case

Use a Python environment containing this checkout's Core and Lab dependencies. The original versions included OR-Tools 9.15.6755, Python 3.12.16, Shapely 2.2.0, Optuna 5.1.0, Pydantic 2.14.4 and NiceGUI 3.17.1. Match versions for comparisons; the project permits a wider range.

From the repository root on Linux, with all output redirected to a newly created disposable directory:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:fpg-lab \
python fpg-lab/src/fpg_lab/experiments/m_series/ma1/docs/solver_optimization_evidence/probe_ma1.py \
  --preset average --hallways 2 --workers 1 --seconds 5 --seed 19 \
  --output fpg-lab/src/fpg_lab/experiments/m_series/ma1/_solver_optimization_trial/average_w1_5s
```

The original investigation additionally prepended its isolated dependency directory to `PYTHONPATH`. No server was started. Cases were run sequentially, with a 150-second outer timeout for each batch-launched child.

| Case ID | Preset argument | Workers | Initial seconds | Seed | Other arguments |
| --- | --- | ---: | ---: | ---: | --- |
| average_w1_5s | average | 1 | 5 | 19 | None |
| average_w2_5s | average | 2 | 5 | 19 | `--downstream` |
| full_w1_5s | default | 1 | 5 | 19 | None |
| full_w2_5s | default | 2 | 5 | 19 | None |
| full_w2_30s | default | 2 | 30 | 19 | `--refinements 1 --downstream` |
| average_w1_seed42_5s | average | 1 | 5 | 42 | None |
| full_w2_seed42_5s | default | 2 | 5 | 42 | None |

The first average/one-worker case was run separately; the remainder followed the listed batch order. This was a limited reconnaissance sample, not randomized statistical benchmarking or an optimization acceptance test.

## Existing contract tests

**Result: 137 passed, 0 failed, 2.45 seconds.** The selection covers semantic contracts implicated by the source review; it is not the whole project suite and does not prove final quality/diversity.

The invocation below is equivalent to the original, with a caller-owned dependency environment and a disposable output path:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=src:fpg-lab \
python -m pytest -q -p no:cacheprovider \
  --basetemp=fpg-lab/src/fpg_lab/experiments/m_series/ma1/_solver_optimization_trial/pytest_tmp \
  tests/floor_plan_solver/test_center_hint.py \
  tests/floor_plan_solver/test_exposure.py \
  tests/floor_plan_solver/test_fully_shared_wall.py \
  tests/floor_plan_solver/test_optional_hallways.py \
  tests/floor_plan_solver/test_infeasibility_analysis.py \
  fpg-lab/src/fpg_lab/experiments/m_series/ma1/tests/test_ma1_flow.py \
  fpg-lab/src/fpg_lab/experiments/m_series/ma1/tests/test_ma1_special_shapes.py \
  fpg-lab/src/fpg_lab/experiments/m_series/ma1/tests/test_ma1_optional_inventory.py
```

Original temporary storage and test files were kept outside the normal MA1 data store. Production-source integrity was compared with the pinned GitHub blob hashes.

## Documentation checks

Documentation placement and public API manifest results are recorded in verification.txt. Checks run against a clean source snapshot plus the intended deliverables, without third-party dependency files or transient researcher notes in the scan. The owner explicitly requested this MA1-local docs directory. No production checker is changed to accommodate it.

| Check | Result |
| --- | --- |
| Integrity of 531 materialized original source files | All match their pinned Git blob hashes. |
| Baseline `python tools/check_docs.py` | Passed. |
| Baseline and final `python tools/generate_public_api_manifest.py --check` | Passed. |
| Documentation check with deliverables | Two placement violations only: the report and prompt are in the requested MA1-local docs directory, which the checker does not recognize as an allowed root. No broken local links. |
