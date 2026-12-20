# FPG Training

Reinforcement learning framework for improving automated floor-plan generation through learned solver hint points.

## Architecture

FPG Training is an independent Python package within the FPG repository.

Dependency direction:

T03-A PPO uses FPG Core. The original SAC commands use FPG Lab and Core.

Core and Lab must not depend on Training.

## Technology Stack

- Python 3.13
- Gymnasium
- Stable-Baselines3 (SAC and PPO)
- PyTorch (CPU)
- NumPy
- TensorBoard

## Project Structure

- `fpg_training/` — Training implementation.
- `configs/` — Training and experiment configurations.
- `tests/` — Training-specific tests.
- `runs/` — Generated logs, models and training artifacts.
- `requirements-windows.txt` — Verified Windows dependency snapshot.

## Current Status

The independent T03-A PPO workflow is documented in the
[T03-A training guide](fpg_training/t03a/README.md). The sections below describe
the original SAC experiments.

The project foundation is complete. Dependencies, package imports, SAC training and TensorBoard have been successfully verified.

MA2 exposes prepared generation and execution with room-centre hints. In debug
mode, solver attempt details include time to the first feasible solution. See
`../fpg-lab/docs/experiments/ma2-architecture.md` for the integration contract.
The scenario catalogue and baseline commands are available as described below.
The single-step Gymnasium environment, SAC training runner and held-out
evaluation commands are available.

The initial configuration is available at `configs/default.toml`. The scenario
and solver sections control catalogue and baseline runs. The reward section is
frozen into each catalogue and used by the environment.

## V3 catalogue and smoke run

From `fpg-training/` on Ubuntu, activate the environment used by V2. Use
`catalogue.json` from the completed V2 training run as the source. The V3
configuration overlays the frozen reward and SAC settings and preserves the
15-second, two-worker solver, the MA2 profile and the 22 training and four
validation scenarios. The catalogue still uses format 2 and `zone-3x3-v1`.
The `v3` field records the source hash and test-set provenance.

```bash
source .venv/bin/activate
v2=runs/sac-w2-v2/catalogue.json
v1_name=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["allocation"]["v1_reference"]["filename"])' "$v2")
v1="runs/$v1_name"
python -m fpg_training.experiments freeze-v3 --catalogue "$v2" \
  --v1-reference "$v1" --output runs/catalogue-v3.json
```

Adjust `v2` and `v1` to the actual artifact locations if needed. Catalogue
preparation takes seconds and runs only MA2 preprocessing. It checks that the
four new test dimensions satisfy the V2 area and aspect filters, differ from
every prepared dimension in the historical catalogues, and preserve V2's
normalization. It prints the selected test IDs. If the exact V1 reference is
unavailable or the fresh floors fail screening, repeat the final command
without `--v1-reference`. The output then records `v2_regression`, which is a
comparison set previously evaluated with seeds 42–46.

V3 gives unknown or infeasible solver outcomes −1. For a feasible but critically
invalid plan, the reward is `1 + 0.5 × pass_fraction` across applicable official
critical evaluators. Geometry integrity, enclosed voids and exterior exposure
get one vote each. If geometry integrity fails, it supplies the only vote
because both other evaluations rely on geometry. Valid plans receive
`2 + 0.90 × quality / 100 + 0.05 × max(0, 1 − first_feasible_seconds / 15)`.
Operational errors raise as before. `episodes.jsonl` records the reward
components and the evaluator votes used for invalid plans. TensorBoard logs
each reward component, including `floorplan/reward_critical`.

Run six episodes and one validation case in a separate directory. Keep the
15-second solver budget so the smoke run can exercise the feasible reward
branches. Allow roughly two minutes, plus Python startup time.

```bash
(
set -euo pipefail
smoke_root=$(mktemp -d runs/v3-smoke.XXXXXX)
smoke="$smoke_root/run"
printf 'Smoke output is in %s\n' "$smoke_root"
validation_id=$(python -c 'import json; print(next(r["id"] for r in json.load(open("runs/catalogue-v3.json"))["scenarios"] if r["split"] == "validation"))')
python -u -m fpg_training.train start --catalogue runs/catalogue-v3.json \
  --output "$smoke" --steps 6 --learning-starts 1 --batch-size 2 --buffer-size 32 \
  --checkpoint-every 3 --validation-every 6 --validation-seeds 42 \
  --validation-scenario-ids "$validation_id" 2>&1 | tee "$smoke_root/console.log"
python - "$smoke" <<'PY'
import json, math, sys
from pathlib import Path
from fpg_training.environment import FloorPlanEnv

run = Path(sys.argv[1])
def read(path):
    return json.loads((run / path).read_text())

catalogue = read('catalogue.json')
config = catalogue['config']
training = read('run.json')['training']
assert (config['training']['episodes'], training['learning_rate'], training['gradient_steps']) == (3000, 0.0001, 2)
assert (config['solver']['initial_time_limit'], config['solver']['workers']) == (15, 2)
assert (config['reward']['critical_bonus_max'], config['reward']['speed_bonus_max']) == (0.50, 0.05)
checkpoints = [read(f'checkpoints/step-{step:012d}/checkpoint.json') for step in (3, 6)]
assert [c['step'] for c in checkpoints] == [3, 6]
assert checkpoints[1]['gradient_updates'] > checkpoints[0]['gradient_updates'] > 0
validation = read('validation/step-000000000006/summary.json')['policy']
assert validation['cases'] == 1 and validation['errors'] == 0 and read('best.json')['step'] == 6
episodes = [json.loads(line) for line in (run / 'episodes.jsonl').read_text().splitlines()]
assert [r['step'] for r in episodes] == list(range(1, 7))
env = FloorPlanEnv(catalogue)
for row in episodes:
    assert row['action_decoder_version'] == 'zone-3x3-v1'
    env.reset(options={'scenario_id': row['scenario_id'], 'solver_seed': row['solver_seed']})
    snapshot = env.snapshot
    spec = snapshot['input']['specification']
    width, length = (spec['floor'][axis] for axis in ('width', 'length'))
    zoning = next(c['settings'] for c in snapshot['effective_solver']['initial']['hard_constraints'] if c['key'] == 'room_zoning')
    blocked = {rule['room_type']: rule['prohibited'] for rule in zoning['rules']}
    rooms = {str(room['id']): room['room_type'] for room in spec['rooms']}
    assert zoning['enabled'] and set(row['hints']) == set(env.room_ids)
    for room, (x, y) in row['hints'].items():
        assert 0 <= x <= width and 0 <= y <= length
        cell = min(2, int(3*x/width)) + 3*min(2, int(3*y/length))
        assert cell not in blocked.get(rooms[room], ())
    if row['passed_critical'] is True:
        expected = 2 + .9 * row['total_score'] / 100 + .05 * max(0, 1 - row['first_feasible_seconds'] / 15)
    elif row['passed_critical'] is False:
        votes = row['critical_checks'].values()
        expected = 1 + .5 * sum(votes) / len(votes)
    else:
        assert row['solver_status'] in ('unknown', 'infeasible')
        expected = -1
    assert math.isclose(row['reward'], expected, abs_tol=1e-6)
    assert math.isclose(sum(row['reward_components'].values()), expected, abs_tol=1e-6)
print('Smoke checks passed', {'run': str(run), 'test_set': catalogue['v3']['test_set'],
      'gradient_updates': [c['gradient_updates'] for c in checkpoints],
      'outcomes': [r['passed_critical'] for r in episodes], 'validation': validation})
PY
)
```

Expect checkpoints at steps 3 and 6, a validation summary and `best.json` at
step 6, and `Smoke checks passed`. Six episodes can miss some outcome types.
Return the catalogue command output and the final smoke line. If the command
fails, send `console.log` from the printed smoke directory and the verification
traceback. The smoke run uses its own model and replay buffer.

## Scenario catalogue and baselines

### V2 catalogue preparation

From the VM checkout, use the full V1 catalogue from the two-worker run.

```bash
cd ~/fpg-core/fpg-training
source .venv/bin/activate
python -m fpg_training.experiments catalogue --config configs/v2.toml --v1-reference runs/catalogue-area-w2-v1.json --output runs/catalogue-v2-10s.json
```

The command prepares 56 explicit width-to-length and target-area candidates
with MA2. It runs zero solver attempts and typically takes a few seconds.
It prints accepted floors, rejected candidates with reasons, split counts,
and overlap with the supplied V1 catalogue. Send the console table and
`runs/catalogue-v2-10s.json` for review before using the split for benchmarking.
Supply the original full V1 catalogue if the path differs on the VM.

The V2 catalogue records prepared dimensions in project units, coverage,
split assignments, V1 reference hash, and normalization across all accepted
floors. Allocation starts from the explicit provisional labels, then balances
the surviving floors toward 75% train, 12.5% validation, and 12.5% test using
seed 42 and prepared area and aspect bands. The test split excludes all
prepared IDs in the supplied V1 reference. Review the actual counts and
coverage in `allocation` before freezing. Preparation can reject large
targets when the MA2 floor limit distorts the requested aspect ratio.

V2 freezes a 10-second initial budget, two workers, solver-selected 1–3
hallways, one attempt, zero refinement rounds, zoning enabled, and a 0.20
maximum speed bonus. Its config also records the planned SAC and validation
settings for Phase 3. The baseline command accepts `train`, `validation`, and
`non_test` for V2. Its `annotated-catalogue.json` retains all accepted floors
and records observed viability only for processed floors.

### V2 solver budget benchmark

From `fpg-training` on the VM, run the same six prepared train and validation
floors and solver seed for each baseline. The four strategies are `none`,
`random`, `grid`, and `zone_random`.

```bash
source .venv/bin/activate
panel=(89x177 94x155 112x141 115x114 140x93 144x108)
time python -m fpg_training.experiments baselines --catalogue runs/catalogue-v2-10s.json \
  --output runs/v2-budget-10s --split non_test --scenario-ids "${panel[@]}" --seeds 42
```

This runs 24 solver attempts, typically a few minutes at the 10-second
budget. The summary includes critical-pass and feasible counts across all
attempts, mean valid quality, median time to first feasible, and total episode
time per strategy. Return `summary.json`, `viability.json`, `results.jsonl`,
and `run.json` from the benchmark directory for the budget decision.

If the 10-second results warrant a longer budget, keep the same panel and
seed. The new catalogue carries forward the frozen scenario IDs, split
assignments, normalization, and profile.

```bash
python -m fpg_training.experiments rebudget --catalogue runs/catalogue-v2-10s.json \
  --initial-time-limit 15 --output runs/catalogue-v2-15s.json
time python -m fpg_training.experiments baselines --catalogue runs/catalogue-v2-15s.json \
  --output runs/v2-budget-15s --split non_test --scenario-ids "${panel[@]}" --seeds 42
```

Use 20 seconds only if the 15-second evidence calls for it. To cache matched
validation baselines after choosing a budget, use its catalogue with
`--split validation --seeds 42 43 44 45 46` and a fresh output path.

### V1 catalogue and baselines

Run the following commands in PowerShell from the `fpg-training` directory, using
the dedicated environment. The defaults use the MA2 `Full` medium preset and
`research-default` profile from MA2's local `state.json`. The catalogue embeds
copies of the selected profile, preset requests, settings and dependency versions.

```powershell
.\.venv\Scripts\python.exe -m fpg_training.experiments catalogue --output runs/catalogue-area-v1.json
.\.venv\Scripts\python.exe -m fpg_training.experiments baselines --catalogue runs/catalogue-area-v1.json --output runs/baseline-area-v1 --seeds 42
```

The first command prepares 15 candidates without solving them. It combines
130, 145 and 155 m² target areas with width:length ratios 1:1, 3:4, 4:3, 2:3
and 3:2. Training translates these ratios into MA2's length:width convention.
Limits use whole project units and round upward to avoid undershooting the
target due to rounding. MA2 may select a smaller floor. The catalogue records
both requested limits and actual dimensions, area, aspect residual, area
retention and coverage. Prepared floors below the independent 130 m² Training
minimum are rejected. Preparation failures, floors retaining less than 70% of
requested area, floors whose aspect ratio differs by more than 5%, and duplicate
actual floors are also recorded under `rejected`.

The frozen Training profile supplies a 15 m² required area buffer and a 10 m²
additional floor-area buffer. The former enters Core's architectural minimum
calculation and the latter its maximum. Neither changes individual room minima.
Training's 130 m² acceptance threshold is a separate post-preparation check.

Accepted floors receive a deterministic seeded training or held-out split.
They are initially marked `unverified`, because preprocessing does not prove
solver feasibility. Check that the catalogue contains both splits and enough
different floor sizes and ratios before running baselines. If it does not,
adjust `configs/default.toml` and write to a new catalogue path. Outputs are
never overwritten by these commands.

The baseline command runs no-hint, seeded random-centre and deterministic grid
hints for each prepared case and seed. It uses one initial attempt, 20
seconds, one solver worker, no refinement, solver-selected hallways and zoning
enabled, as configured in the catalogue. The first command above is inexpensive
preprocessing. The second can perform up to 45 full generation runs for the
15 candidate floors and may take several minutes or longer. Review the
catalogue before starting it. Add seeds, for example `--seeds 42 43 44`, for a
more informative comparison after the initial run. Use `--split train` or
`--split held_out` to run one split.

The output directory contains a frozen `catalogue.json`, run settings in
`run.json`, one flushed record per attempt in `results.jsonl`, aggregate counts
and timings by strategy and split in `summary.json`, and per-floor observations
in `viability.json`. `solved-catalogue.json` includes only floors where at least
one baseline found a solution. A `not_demonstrated` result does not establish
infeasibility. Median and 95th-percentile first-feasible times include successful
timings only. Compare feasibility, critical validity and valid-plan quality
before timing. Episode throughput includes all pipeline stages.

A useful first result has both train and held-out floors, valid solver statuses
for all attempts, first-feasible timing for solved attempts, and no unexpected
setup, opening or evaluation errors. Some timeouts or infeasible cases can be
useful evidence. Send the catalogue, `summary.json`, `viability.json` and
`results.jsonl` for analysis. Keep the frozen catalogue with those results. If
the process is interrupted, completed records remain in `results.jsonl`; start
a new output directory for a fresh complete comparison.

Both commands show terminal tables and live elapsed time and estimated remaining
time. The estimate is based on completed cases and can vary considerably. The
baseline display repeats its solver limit and worker count while an attempt is
running. Expected `unknown` and `infeasible` results appear without tracebacks;
unexpected failures retain diagnostics. The configuration embedded in the
catalogue controls the baseline run. Recreate the catalogue after changing
`default.toml`, using a new output path.

## Single-step Gymnasium environment

`fpg_training.environment.FloorPlanEnv` takes a catalogue path or dictionary and
defaults to its `train` split. Use `split="held_out"` for V1 evaluation or
`split="validation"` for V2 validation. Use the same full catalogue across
splits so their normalization constants agree. A V1 baseline run's
`solved-catalogue.json` retains only cases with an observed
feasible solve. This is evidence from the recorded seeds, not a guarantee that
every action or new solver seed will succeed.

Each reset selects a case, derives a solver seed from Gymnasium's RNG, and runs
MA2 preparation. Its observation is a fixed `float32` vector. The first eight
values are selected floor width, length, area and length/width aspect ratio,
minimum coverage, minimum and maximum hallway counts, and zoning enabled. Width
and length are divided by the largest axis in the entire catalogue, area by the
largest catalogue floor area, and aspect by the largest catalogue length/width
ratio. Hallway counts are divided by 10. The remaining four values per room,
in the catalogue's room order, are prepared minimum and maximum widths and
minimum and maximum areas, divided by the same axis and area constants.
`env.normalization` exposes those constants for a future checkpoint. The Box
upper bound is infinite because valid room bounds can exceed a catalogue floor;
Gymnasium's checker may warn about this.

The Full action has 20 values in `[-1, 1]` and its observation has 48 features.
V1 maps each pair over the full prepared floor. V2 maps each pair to room
centres allowed by the effective MA2 3×3 zoning grid, with row zero at the
front. The decoder gives each permitted cell equal probability for uniform
actions. The seeded `zone_random` baseline uses the same decoder. Hallways
have no learned hint. One call to
`step` invokes one initial MA2 attempt and returns `terminated=True` and
`truncated=False`. Its `info` includes the solver status, seed, hint coordinates,
timing, scoring and individual reward components. The frozen reward settings
give unsuccessful attempts -1, feasible but critically invalid plans 1, and
critically valid plans 2 plus quality and speed bonuses. The small speed bonus
can outweigh a sufficiently small quality difference. Unexpected execution,
opening, scoring or timing errors raise an exception instead of becoming
training transitions.

To manually check one real random episode from PowerShell in `fpg-training`,
using an existing completed baseline catalogue, run:

```powershell
.\.venv\Scripts\python.exe -c "from fpg_training.environment import FloorPlanEnv; e=FloorPlanEnv('runs/baseline-area-v1/solved-catalogue.json'); o,i=e.reset(seed=42); print('reset',o.shape,i); o,r,t,tr,i=e.step(e.action_space.sample()); print('result',r,t,tr,i)"
```

The command performs one solver attempt and can take longer than its configured
20-second initial limit because preparation and later pipeline stages also take
time. A result prints the reward, `True False` for termination and truncation,
and details including `attempt_count` equal to 1. `unknown` is a valid outcome.
For analysis, share the printed reset and result lines, including any error.

## SAC training

### V2 training and validation

Use the chosen frozen catalogue for a fresh SAC run. V2 defaults to CPU,
seed 42, gamma 0, one environment, 100 warm-up episodes, batches of 256,
a 100,000-entry replay buffer, learning rate 0.0003, one rollout step per
update cycle, four gradient steps, and automatic entropy. The effective
settings and decoder are recorded in the run and checkpoint metadata.

Checkpoints are saved every 100 episodes. Every 500 episodes, a separate
process loads the saved checkpoint and validates deterministic policy hints
on all validation cases with solver seeds 42–46. Validation writes its
attempts and metrics under `validation/` and its TensorBoard metrics under
`tensorboard/validation/`. It retries interrupted intervals on resume and
keeps partial results in `.partial` directories. `best.json` ranks completed
validation results by critical-pass rate, valid quality, feasibility rate,
and lower median first-feasible time. The earlier checkpoint wins an exact
tie. Resume uses the latest saved checkpoint.

Run a separate four-episode VM smoke against the chosen 15-second catalogue.
It uses one validation floor and one seed and runs five solver attempts.

```bash
cd ~/fpg-core/fpg-training
source .venv/bin/activate
python -m fpg_training.train start --catalogue runs/catalogue-v2-15s.json \
  --output runs/sac-w2-v2-smoke --steps 4 --checkpoint-every 4 \
  --learning-starts 1 --batch-size 2 --buffer-size 1000 \
  --validation-every 4 --validation-scenario-ids 94x155 --validation-seeds 42
```

Check `run.json`, `checkpoints/step-000000000004/checkpoint.json`,
`validation/step-000000000004/summary.json`, and `best.json`. The checkpoint
should report 12 gradient updates and validation should contain one policy
attempt. If episode four was saved but validation was interrupted, complete
that interval without additional training episodes:

```bash
python -m fpg_training.validation runs/sac-w2-v2-smoke 4
```

### V1 training

The runner uses the training split of a frozen catalogue, one environment,
CPU, SAC `MlpPolicy` and `gamma=0`. From PowerShell in `fpg-training`, run a
short real smoke test with:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.train start --catalogue runs/baseline-area-v1/solved-catalogue.json --output runs/sac-smoke-v1 --steps 4 --checkpoint-every 4 --learning-starts 1 --batch-size 2 --buffer-size 1000
```

This runs four MA2 episodes, each with one solver attempt. It may take several
minutes. The small learning-start and batch settings allow policy updates during
the smoke test. They are not a recommendation for a longer experiment. Without
these overrides the runner uses 100 learning-start steps, a batch size of 256
and a replay capacity of 100,000. Standard SB3 SAC defaults apply otherwise.
Each output directory must be new, and each checkpoint contains a model, replay
buffer and step metadata. The run also saves the catalogue, normalization,
room order, configuration, episode records and TensorBoard events.

Resume from the latest completed checkpoint with additional steps:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.train resume --run runs/sac-smoke-v1 --checkpoint runs/sac-smoke-v1/checkpoints/step-000000000004 --steps 2 --checkpoint-every 2
```

New checkpoints save the model, optimizer, replay buffer, random-generator state
and pending prepared environment state, with file and catalogue hashes. Resume
checks these hashes and restores the saved states. Identical trajectories are not
guaranteed across platforms, solver versions or hardware. Earlier checkpoints
without random state remain loadable and restart the environment's random stream.
Checkpoints are published after completed training chunks. If interrupted or if a solver error stops a run, resume from
the latest completed checkpoint. Episode records after that checkpoint remain in
the log and may be repeated after resumption. Their `segment` identifies each
separate invocation.

To inspect metrics while training, open a second PowerShell in `fpg-training`:

```powershell
.\.venv\Scripts\tensorboard.exe --logdir runs/sac-smoke-v1/tensorboard
```

Open the local address printed by TensorBoard. The run should show four episode
records, a checkpoint at step 4 and nonzero gradient updates in its
`checkpoint.json`. After resuming, expect step 6 and six episode records when
the first run completed without interruption. Share `run.json`,
`episodes.jsonl`, the checkpoint metadata and console output for review.

## Held-out evaluation and checkpoint selection

V2 `run` and `batch` default to the validation split; pass `--split test`
to evaluate the frozen independent test split. Both compare no hints, grid,
unrestricted random, zone-aware random, and deterministic policy hints on the
same cases and solver seeds. V1 uses `held_out` only. Reuse requires matching
the catalogue version, decoder, normalization, effective profile, solver settings,
cases, and seeds. Checkpoint selection accepts V2 validation results only.
Test evaluation neither trains the model nor changes `best.json`.

After selecting a checkpoint, run the independent test once in a fresh output
directory (adjust paths and seeds for the saved run):

```bash
python -m fpg_training.evaluate run --run runs/sac-w2-v2 \
  --checkpoint runs/sac-w2-v2/checkpoints/step-000000001000 \
  --output runs/eval-sac-w2-v2-test --split test --seeds 42 43 44 45 46
```

Run a paired comparison against the three existing baselines from PowerShell in
`fpg-training`. This example uses the resumed smoke-test checkpoint:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.evaluate run --run runs/sac-smoke-v1 --checkpoint runs/sac-smoke-v1/checkpoints/step-000000000006 --output runs/eval-smoke-v1 --seeds 42
```

Every held-out floor and seed runs once each with no hints, random hints, grid
hints and deterministic policy hints. All four use the same frozen catalogue,
solver configuration and explicit solver seed. For four held-out floors, this
is 16 MA2 runs and can take several minutes. Multiple seeds can be supplied.
The new output directory contains the evaluation settings, flushed case records
and summary. Compare critical-pass rate across all attempts first, followed by
valid-plan quality, feasibility rate and first-feasible timing. The six-step smoke model has not
trained long enough to support conclusions about policy performance.

To identify the best model from one or more completed evaluations, supply their
directories:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.evaluate select-best --run runs/sac-smoke-v1 --evaluations runs/eval-smoke-v1 --output runs/sac-smoke-v1/best.json
```

For a meaningful comparison, pass several evaluation directories after
`--evaluations`. Selection checks that they share the same frozen catalogue,
ordered held-out cases, seeds and baseline strategies, and that records match
their summaries without operational errors. It ranks policy results by critical
pass rate over all attempts, mean quality among critically valid plans,
feasibility rate over all attempts, and median first-feasible time, in that order.
If no valid quality or first-feasible time is available, that metric ranks below
available values. Ties select the earlier checkpoint. `best.json` points to the
selected checkpoint and preserves its evaluation summary. The latest training
checkpoint remains separately available in `checkpoints/`. Selection never
overwrites an existing output file.

For review, share `evaluation.json`, `summary.json` and `results.jsonl` from
each evaluation, plus `best.json` if selection was run. An interrupted
evaluation retains completed records but has no completed summary. Start a new
output directory to rerun it.

## Development

Use the dedicated `.venv` environment. Install Lab explicitly or use the
`legacy` extra for the SAC commands. T03-A PPO requires only Core and the
Training dependencies.

Generated training artifacts must remain under `runs/` and must not be tracked by Git.

## Windows preflight and migration preparation

A catalogue freezes the training configuration. Set `learning_starts`,
`batch_size`, `buffer_size` and `checkpoint_every` in `configs/default.toml`
before creating a new catalogue. CLI options override these values. Older
catalogues without those settings retain the original defaults. The runner
prints its effective settings and shows rolling metrics over the last 100
completed episodes. Omit `--checkpoint` when resuming to use the latest
completed checkpoint. Partial checkpoint directories are ignored.

Inspect the latest completed checkpoint and verify its model, replay buffer,
observation contract and hashes without solving a floor plan:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.preflight --run runs/sac-smoke-v1
```

Legacy checkpoints have no recorded hashes, so preflight reports their integrity
as unavailable. New checkpoints include package versions, Python version,
platform and repository revision when Git is available. Differences in package
versions are reported for review. Checkpoint files contain Python pickle data
and must come from a trusted source.

A matched baseline run can be reused with `--baseline runs/baseline-area-v1`
on the `evaluate run` command. Profile, solver settings, room IDs, versions,
held-out cases and requested seeds must match. Missing, duplicate or failed
baseline records stop evaluation. Reused results retain their original timing.
To evaluate several checkpoints sequentially, use:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.evaluate batch --run runs/sac-smoke-v1 --checkpoints runs/sac-smoke-v1/checkpoints/step-000000000004 runs/sac-smoke-v1/checkpoints/step-000000000006 --output runs/eval-batch-v1 --seeds 42 --baseline runs/baseline-area-v1
```

The batch creates one evaluation directory per checkpoint and reuses the first
compatible set of baseline records. Pass those directories to `select-best`.
The `best.json` record identifies the selected checkpoint, while resume defaults
to the latest completed checkpoint. Existing outputs are not overwritten.

For migration, transfer the repository checkout plus the selected run directory,
including its frozen `catalogue.json`, `run.json`, checkpoints and evaluation
records. Exclude `.venv` directories and temporary test artifacts. Evaluation
records created by the updated code use run-relative checkpoint references.
Legacy Windows references resolve by checkpoint name and are verified by model
hash before selection. Do not assume bit-for-bit solver reproducibility across
operating systems or hardware.

After the Ubuntu VM is authorized and ready, use a separate Python 3.13 virtual
environment. Install compatible CPU PyTorch and install this checkout's Core,
Lab and Training projects in editable mode using their `pyproject.toml` files.
The Windows dependency snapshot contains Windows-specific packages and is not
a Linux lockfile. Run the preflight command in the new environment, review
version differences, then perform a small resume and matched evaluation before
long training. The Linux dependency resolution and cross-platform resume have
not yet been tested.

From the repository root on Ubuntu, the intended starting commands are:

```bash
python3.13 -m venv fpg-training/.venv
source fpg-training/.venv/bin/activate
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e . -e ./fpg-lab -e ./fpg-training
cd fpg-training
python -m fpg_training.preflight --run runs/sac-smoke-v1
```

Resolve and record compatible package versions on the VM before resuming. The
preflight command reports saved and installed version differences when recorded.

### Manual Windows validation

For a bounded recovery check, start eight episodes with a checkpoint every four:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.train start --catalogue runs/baseline-area-v1/solved-catalogue.json --output runs/sac-recovery-v1 --steps 8 --checkpoint-every 4 --learning-starts 1 --batch-size 2 --buffer-size 1000
```

After the step-4 checkpoint is printed, interrupt with Ctrl+C. Then inspect and
resume for four additional episodes:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.preflight --run runs/sac-recovery-v1
.\.venv\Scripts\python.exe -m fpg_training.train resume --run runs/sac-recovery-v1 --steps 4 --checkpoint-every 4
```

Expect preflight to report verified integrity and step 4, and resume to produce
step 8. If step 8 had already completed before interruption, preflight reports
8 and resume produces step 12 instead. Checkpoints after a completed chunk are
retained. Episode records from an interrupted chunk may be repeated under a new
segment. Share `run.json`, `episodes.jsonl`, checkpoint metadata and console
output for review. Use the evaluation batch command above for a separate paired
comparison, then provide each evaluation's `evaluation.json`, `summary.json` and
`results.jsonl`. A short pilot's size should be chosen after measuring actual
episode throughput and reviewing the evaluation results.
