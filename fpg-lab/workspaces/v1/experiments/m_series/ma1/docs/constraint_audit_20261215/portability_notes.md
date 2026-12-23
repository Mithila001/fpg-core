# Windows and relocated-folder reproduction

Use the complete downloadable audit bundle. Raw input/configuration snapshots
and the full run archive are intentionally omitted from the Git branch change
after automatic approval review blocked publishing those payloads. The branch
contains the reports, aggregate results and executable research code.

The benchmark harness received metadata/platform-only portability changes.
No model construction, candidate implementation, search parameter, budget,
callback, objective or validation criterion changed. Both edited scripts were
written to temporary sibling files and atomically replaced, avoiding partial
source reads while the serial confirmation batch was active.

## Changes

`benchmark.py` now tolerates Windows lacking the Unix `resource` module. On
Windows, peak RSS is `null` and `environment.peak_rss_available` is false.
Existing Linux RSS conversion and values are unchanged. macOS uses its byte
units when converting `ru_maxrss` to MiB.

Linux CPU affinity requests use the same `os.sched_setaffinity` operation and
same CPU list. Affinity reads are now conditional on platform support. If the
APIs are unavailable, the result records the requested CPU list, a null observed
affinity and `affinity_status="unsupported_on_this_platform"`; it does not claim
to have restricted the process. `num_search_workers` is still passed unchanged.

`verify_layouts.py` resolves missing recorded input paths after relocation by
rebasing the portion beneath the named audit directory onto its current
location. It handles old Linux and Windows absolute paths, including both
separator styles. Existing local paths retain their previous interpretation.
It does not search arbitrary directories by basename or substitute another
snapshot. Missing required inputs still raise an explicit error. This applies
to recorded snapshots, refinement starts and pinned results.

`run_batch.py` already uses platform-specific path separators and a subprocess
argument list, so paths containing spaces work without shell quoting. It was
not edited. Its existing-result check intentionally requires matching arguments
and candidate hashes. Do not treat already-recorded timings as new measurements.

## Complete matched reproduction manifest

Use **`reproduce_manifest.json`**, which contains **six baseline controls plus
18 candidates**, grouped as one baseline and three candidates for each of the
six input/seed combinations. The controls were matched by snapshot, seed,
worker count, budget, refinement input and CPU request from
`contacts_and_controls_manifest.json` and
`structure_and_combinations_manifest.json`. The 18 candidate entries come from
`confirmation_manifest.json`. All 24 cases keep their original settings and
IDs, and all four referenced snapshots are included.

The original `confirmation_manifest.json` contains only candidates. Running it
alone is not a matched reproduction. **Never compare a locally generated
candidate against a cloud-generated control.** The full new manifest has a
720-second aggregate solve cap, plus imports, construction and other overhead.

Before measuring, keep archived results separate from new local results. Either
use a clean checkout without an extracted `runs/` folder, or rename that folder
to `recorded_runs/`. The commands below perform that rename only on the user's
reproduction copy. No archived run was renamed or changed during this audit.
This separation matters because analysis scripts read all results in `runs/`.
Keeping the original case IDs preserves their confirmation classification.

## Suggested PowerShell commands for the README

Run from the FPG-Core repository root with the complete audit folder extracted
under its existing MA1 docs location. Use the Lab virtual environment containing
the project's dependencies and OR-Tools 9.15.6755. Match the recorded source
revision; dependency and platform differences are recorded but may change
timings and search trajectories.

```powershell
$Audit = (Resolve-Path "fpg-lab\fpg_lab\m_series\ma1\docs\constraint_audit_20261215").Path
$Python = (Resolve-Path "fpg-lab\.venv\Scripts\python.exe").Path
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = "$(Resolve-Path 'src');$(Resolve-Path 'fpg-lab')"

# Keep archived cloud results outside the directory used for local analysis.
if (Test-Path (Join-Path $Audit "runs")) {
    if (Test-Path (Join-Path $Audit "recorded_runs")) {
        throw "Choose another archive folder before moving the existing runs."
    }
    Rename-Item -LiteralPath (Join-Path $Audit "runs") -NewName "recorded_runs"
}
& $Python (Join-Path $Audit "run_batch.py") (Join-Path $Audit "reproduce_manifest.json")

# Verify the newly generated layouts using local inputs and a fresh report.
& $Python (Join-Path $Audit "verify_layouts.py") `
    --glob "runs/confirm_*/result.json" `
    --output (Join-Path $Audit "windows_layout_verification.json") `
    --require-source-match
```

For a shorter reproduction, copy `reproduce_manifest.json` and retain complete
matching control/candidate groups. Preserve the `confirm_` ID prefix if using
the supplied phase-classifying analysis scripts. For a fresh repeat, archive
the previous local `runs/` separately and choose a new verification report
filename; otherwise already-recorded results or checks can be reused.

The Windows command does **not** enforce a two-CPU affinity or a 2 GB memory cap.
Those unsupported controls are reported explicitly. It can measure candidate
versus control on that workstation but cannot certify a constrained Ubuntu VM.

## Linux reproduction

Run from the repository root using the normal installed Lab environment. These
commands assume logical CPUs 0 and 1 are available, matching the manifest's
default affinity request. If another CPU pair must be used, change it equally
for all baseline and candidate entries in a copied manifest and record that
environment difference.

```bash
audit_dir="$(pwd)/fpg-lab/src/fpg_lab/experiments/m_series/ma1/docs/constraint_audit_20261215"
python_bin="$(pwd)/fpg-lab/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$(pwd)/src:$(pwd)/fpg-lab"

if [ -d "$audit_dir/runs" ]; then
    if [ -e "$audit_dir/recorded_runs" ]; then
        echo "Choose another archive folder before moving the existing runs." >&2
        exit 1
    fi
    mv "$audit_dir/runs" "$audit_dir/recorded_runs"
fi
"$python_bin" "$audit_dir/run_batch.py" "$audit_dir/reproduce_manifest.json"
"$python_bin" "$audit_dir/verify_layouts.py" \
    --glob 'runs/confirm_*/result.json' \
    --output "$audit_dir/linux_layout_verification.json" \
    --require-source-match
```

The benchmark's two-CPU affinity does not impose a 2 GB memory cap. Archived
summaries and verification reports describe the original experiment; generate
new summary and verification output for the new local `runs/` rather than
presenting archived conclusions as local measurements.

## Checks performed

All three scripts passed AST syntax parsing and their `--help` entry points on
Linux. These checks ran on CPU 2 and did not build or solve a floor-plan model.
Actual Windows execution was not available and is not claimed. Exact old/new
script hashes and the check results are in `portability_changes.json`.
