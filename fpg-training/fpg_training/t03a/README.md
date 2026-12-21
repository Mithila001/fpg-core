
# T03-A PPO training

This experiment learns to refine hint maps using copied T03-A geometry and scoring.
PPO and Optuna use the evaluator. The evaluation mode uses the copied MA2 pipeline
and Core's solver, post processing, openings, and official floor plan scoring.
The copied source paths and SHA-256 hashes are in [sources.json](sources.json).
The Training package includes the frozen evaluator settings and records installed
package versions with each run. The SAC entry points still use Lab.

The default catalogue contains 16 medium residential inventories, five width-to-length
ratios and three area bands, for 240 scenarios. Areas scale with prepared room
minima. MA2 preprocessing checks each hallway count and translates the catalogue's
width-to-length ratios to Core's length-to-width convention. Inventories stay
together across splits. The default allocation is 180 training, 30 validation and
30 test scenarios. The development catalogue keeps only square, moderate
scenarios from training and validation. It contains 12 training cases and two
validation cases at the default seed.

The first action chooses among feasible hallway counts and initializes a hint map.
Later actions choose one object and move its center, with optional hallway rotation
and length selection. The default Euclidean displacement limit is 10% of the
shorter floor dimension. The action coordinates in order are hallway count,
object index, horizontal displacement, vertical displacement, hallway orientation
and hallway length. Discrete choices occupy equal bins in the continuous action
space. The observation includes masks for missing objects and unavailable counts.
T03-A normally recomputes ordinary room areas when hallway lengths change. PPO
reserves the shortest eligible hallway lengths when sizing ordinary rooms so
that those footprints stay fixed. Scoring uses each hallway's actual geometry
and the original evaluator weights. The evaluator score change divided by 100 is
the per-move reward. The terminal bonus uses the best score seen, including the
initial map.

The validation panel holds scenario IDs, seeds, guided conditions, and adjustments
per object constant across trials. The selected hallway count determines object
count and therefore total adjustments. Validation uses deterministic inference.
Optuna compares best validation quality at the same environment step counts.
The default study targets 30 cumulative attempts. Set `target_trials = 100` in
a TOML override to extend it. The optional confirmation retrains the top three
configurations at a common budget with three seeds, then ranks their means. The
winning configuration contributes its original trial's best checkpoint.

Final evaluation compares six strategies using the same specification, hallway
count, solver seed and budget for each matched group. All strategies that supply
hints pass room and hallway centers to the solver, following the source T03-A
comparison. Learned hallway orientation and length affect the evaluator's choice
of hint map. The optional `agent_select_hallways` comparison adds a separate
zoned RL strategy for testing the policy's hallway choice. Quality means use
critically valid plans. Correlations record their sample sizes and remain empty
when the data do not support a coefficient.

Use [default.toml](default.toml) as the configuration reference. Pass a TOML
file containing only overrides with `--config`. The default PPO budgets are
starting settings and should be calibrated using the benchmark. Training steps
and validation intervals must be multiples of the rollout size, including the
number of parallel environments. The study needs a single process per output
directory. Time budgets are in seconds. Set `training.seconds`, `study.seconds`,
`confirmation.seconds`, and `solver.budget_seconds` separately. Solver time
limits apply to CP-SAT, so model setup, post processing, and scoring can add
to elapsed time.

Run from `fpg-training` in PowerShell with Python 3.13 from the existing
`.venv`:

```powershell
.\.venv\Scripts\python.exe -m fpg_training.t03a catalogue --output runs/t03a-catalogue
.\.venv\Scripts\python.exe -m fpg_training.t03a benchmark --output runs/t03a-benchmark
.\.venv\Scripts\python.exe -m fpg_training.t03a single-trial --output runs/t03a-single
.\.venv\Scripts\python.exe -m fpg_training.t03a optimization --output runs/t03a-study
.\.venv\Scripts\python.exe -m fpg_training.t03a evaluation --model-run runs/t03a-single --output runs/t03a-evaluation
```

Repeat the same command and output directory to resume. PPO resumes model and
optimizer state from the last completed update. The partially collected rollout
and active episodes are recreated. Best checkpoints are separate from the latest
recovery ZIP. The study records trials in SQLite. Solver evaluation saves each
finished attempt group member atomically and skips those files on resume. Keep the
frozen input settings with each run. Use a new output directory for different
catalogues, scoring settings or final comparison panels.

The run produces `report.md` and `report.json`, configuration and catalogue
snapshots, per-trial `progress.json` and `episodes.jsonl`, trial rankings in
`trials.json` and `trials.csv`, and `solver-results.csv` when evaluation runs.
Solver case files retain final floor plans, scored hint maps and errors. The
report includes time and on-disk artifact sizes.

TensorBoard records PPO, episode, and validation metrics at their training steps.
Each trial and confirmation seed has a separate `tensorboard/` directory.
For new Optuna studies, point TensorBoard at the study's `study-tensorboard/`
directory for trial scores and the running best. Point it at a specific trial,
confirmation seed, or historical study directory for the detailed series.

## Focused V2 experiment on Ubuntu

After synchronizing the checkout, start training in the existing `fpg-training`
tmux session and use its existing Python environment.

```bash
cd ~/fpg-core/fpg-training
set -o pipefail
mkdir -p runs/t03a-v2/tensorboard
.venv/bin/python -u -m fpg_training.t03a v2 --config configs/t03a-v2.toml \
  --output runs/t03a-v2 2>&1 | tee -a runs/t03a-v2/console.log
```

Add `--trial21-checkpoint /path/to/trial-0021/best.zip` to include a compatible
historical PPO checkpoint in the comparison. Use a fresh output directory to
start a fresh model. Reuse the same directory and configuration to recover
training from its latest completed update. The refinement stage restarts on
retry. The 100,000-step target rounds up to 100,352. Validation runs at step
zero, every 8,192 steps, and at the final update. The checkpoint with the
highest mean best validation score is selected, including step zero if it wins.

The validation panel balances the held-out room inventories, aspect ratios and
space conditions. The default split contains two validation room inventories,
so the results cover variants of those two configurations. The comparison
reuses that panel, with two seeds and two initialization methods. It fixes
hallway count at two or the nearest eligible count. Random refinement keeps
the best candidate from its walk. Greedy refinement keeps only proposals that
strictly improve its current score. Both use the same seeded proposal stream.
Every active method uses one initialization evaluation and ten adjustments per
object by default. The untouched reference uses one evaluation. The trained and
untrained PPO use deterministic inference. The comparison reports geometry and
score effects of proposed adjustments, including rejected greedy proposals.
Hallway orientation and length change percentages use hallway adjustments as
their denominator. The training and validation diagnostics record agent-chosen
hallway counts.

From a second pane in `~/fpg-core/fpg-training`, use:

```bash
tail -f runs/t03a-v2/console.log
du -sh runs/t03a-v2
```

Use the existing TensorBoard pane to stop its foreground process with Ctrl+C,
then start it with the V2 log directory. Keep the listener at its existing
address and open the existing HTTPS URL.

```bash
cd ~/fpg-core/fpg-training
mkdir -p runs/t03a-v2/tensorboard
.venv/bin/tensorboard --logdir "$PWD/runs/t03a-v2/tensorboard" --host 127.0.0.1 --port 6006
```

The dashboard shows one run named `v2`. Its 12 default scalars cover learning,
validation, adjustment behavior and throughput. Set `training.tensorboard_detailed`
to `true` in a fresh run configuration for PPO and per-episode diagnostics.
To inspect historical data deliberately, stop TensorBoard and point its
`--logdir` at the historical run or the full `runs` directory.

V2 writes `report.md`, `report.json`, `validation.csv`, and `refinement.csv`.
Find the compact archive at `runs/t03a-v2/results-summary.zip`. It contains
the reports and comparison data. Checkpoints, event files and console logs
stay in the run directory. The archive is also written when the CLI handles
an interruption or failure.

V2 uses the hint-map evaluator only. To run the optional solver assessment,
use the separate `evaluation` mode with the V2 model run and a separate
output directory:

```bash
.venv/bin/python -u -m fpg_training.t03a evaluation --config configs/t03a-v2.toml \
  --model-run runs/t03a-v2 --output runs/t03a-v2-solver
```

For a fresh final assessment, set `solver.exclude_scenarios` to the IDs in
earlier solver evaluation manifests under `evaluation.json` before running
that command. The V2 solver panel spreads the eligible independent test cases
across room inventories, ratios and space conditions. The six existing
strategies use matched solver limits, seeds and fixed counts. Set
`solver.agent_select_hallways = true` to add a separately reported
agent-selected hallway comparison.

## Milestone 1 on Windows

Run from `fpg-training` in PowerShell using the existing dedicated environment.

```powershell
.\.venv\Scripts\python.exe .\verify_t03a.py
```

The script checks imports and runs the targeted pytest suite. It generates a
14-case development catalogue, benchmarks 30 evaluator calls and a 32-step PPO
run, trains a 64-step PPO pilot, and runs one Optuna trial through checkpoint
selection and six matched two-second solver runs. Allow approximately one to
three minutes on a local CPU. Each subprocess has a three-minute timeout.
The final line should read `passed: runs\t03a-milestone-1-…\verification.json`.
A short solver run can return `unknown`. Success requires six recorded comparison
cases with zero operational errors and a completed Optuna trial with a saved model.

Return the timestamped directory path and `verification.json`. If it fails,
include the relevant traceback or stage log from that directory. Reported
throughput is available in `benchmark\report.json`.

Resume a failed verification with `verify_t03a.py --resume runs\t03a-milestone-1-<timestamp>`.
Passed stages are skipped and new output is appended to the unfinished stage logs.

## Milestone 2 on Ubuntu

After manually transferring the verified checkout to the VM, run from the Core
repository root. These commands use Python 3.13 and a dedicated CPU-only environment.
If `python3.13` is missing, provision it through the VM's normal package setup first.

```bash
python3.13 --version
python3.13 -m venv fpg-training/.venv
source fpg-training/.venv/bin/activate
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e . -e ./fpg-training
python -m pip check
python -c 'import fpg_core, gymnasium, optuna, ortools, shapely, stable_baselines3, torch; assert torch.version.cuda is None; print("CPU PyTorch", torch.__version__)'
nproc
free -h
df -h .
cd fpg-training
probe="runs/t03a-vm-probe-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$probe"
time python -u -m fpg_training.t03a benchmark --development --config configs/t03a-vm-probe.toml --output "$probe" >"$probe/console.log" 2>&1 &&
  cat "$probe/benchmark.json" &&
  du -sh "$probe"
printf 'Probe files: %s\n' "$probe"
```

The probe measures 100 hint evaluations, one 128-step PPO rollout with the
production network and optimizer settings, and two validation episodes on
one development scenario. Allow one to five minutes after dependency setup.
Success requires a completed `report.json`, a best validation checkpoint,
and positive evaluator and PPO throughput in `benchmark.json`.
Return the CPU, memory, disk, elapsed time, and disk usage output, plus
`benchmark.json` and `benchmark-training/progress.json`. If the probe fails,
return the last 40 lines of `console.log`. These results will set the overnight
training and validation budgets.
