# P-03-A — flagship solver workspace

This is the V2 baseline copied from V1 MA2. It retains the MA2 profile
schema and uses its own Core, settings and run storage.

Uses the [Workspace V2 Core snapshot](../../../README.md).

P-03-A generates floor plans from requirements using preprocessing, an initial
CP-SAT solve, optional refinement, post-processing, openings and architectural
evaluation. Its interactive workspace and direct Python API share one pipeline.
See the [architecture note](../../../../../docs/experiments/ma2-architecture.md) for
ownership and failure behavior.

## Interactive use

From `fpg-lab/` with the Lab environment active, run
`python -m fpg_lab run v2/p03a`. Open `http://127.0.0.1:8083/` or pass
`--port` to choose another port. The Lab host also discovers the experiment at
`/experiments/p03a`.

Select or edit a requirements preset and configuration, choose hallway and
refinement settings, then start a run. The workspace supports saved presets and
profiles, background execution, progress, cancellation, history, retry and
result export. Run views provide stage inspection, post-processing and opening
visualizations, evaluation and solver diagnostics. Infeasibility analysis runs
separately from generation and records its results with the run.

Fixed, random and solver-selected hallway modes accept counts from 1 to 10.
Random selection uses the resolved seed. Solver mode supplies hallway candidates
and lets the solver choose active hallways. Refinement A or B can be applied for
up to five rounds. Unsuccessful refinement rounds leave the latest successful
plan available for subsequent stages. Retry uses the saved input snapshot.

For a saved headless run, use
`python -m fpg_lab run v2/p03a --preset Full --profile research-default`.

## Configuration and local data

V2 Core supplies the computational defaults. P-03-A resolves them through
`default_profile()` and stores complete effective profiles under its existing
configuration keys. The bundled `configuration.default.toml` contains profile
schema versions. Project dimensions use project units, and areas use square project
units. The bundled `requirements.default.toml` and
`requirements.average.toml` seed the Full and Average presets. Named local
profiles and presets may differ from those bundled defaults.

P-03-A evaluates the completed floor plan after opening generation. Its functional
weights are exterior shape 17, room size 17, room relationships 8.5, floor traffic
12.75, private zone 8.5, living space 8.5, room placement 12.75, and natural
ventilation 15 (total 100). Natural ventilation uses the V2 Core evaluator and its
existing eight-direction analysis. Hallways, verandas and garages remain in the
airflow network but do not receive direct room scores. Ventilation calculation
failures score zero and include an error finding; valid stagnant airflow remains a
calculated low score. No eligible rooms is not applicable. The Evaluation view
shows eligible room scores, weighted average age-based ACH, target ACH and
reliability. Its room colors use an absolute red-to-yellow-to-green 0–100 scale;
failed analyses show no room colors. The profile dialog exposes ventilation enable
and weight controls, while evaluator-specific settings remain in the existing
configuration document.

Active evaluation profile version 5 applies the current functional weights and
adds the ventilation evaluator while retaining existing evaluator settings and
enable choices. The bundled Full and Average requirement presets keep their room
requirements and remain independent of evaluation settings; the additional m house
preset is unchanged.

Each small, medium and large room sizing variant stores `min_width`,
`max_width`, `min_area` and `max_area` in its `sizes` entry. Compilation
preserves these limits. The garage minimum length and veranda aspect ratio
remain separate shape constraints. Hallway widths and minimum area come from
the hallway settings, and category lengths are references for new runs.
Existing P03A profiles with a shared width and area pairs still compile. To set
independent widths, replace all three area pairs for that room type with
explicit limits and remove its shared width or veranda depth field.

Bundled state lives in `config/state.toml`. Lab writes local edits to
`config/local/v2/p03a/state.toml` and compressed runs to `data/v2/p_series/p03a/runs/`.
The runtime owns the process lock and atomic state writes.

Opening policy version 4 stores remaining-space centering thresholds on each
door policy. Ordinary doors use 6 project units; bathroom and attached bathroom
doors use 3; cased openings use 10. A cased opening prefers 1 unit of clearance
at each analyzed shared-wall endpoint when feasible, while its hard minimum
remains zero. The clearance preference may reduce the selected opening width
within the configured 9–25 unit range. Active version 3 profiles migrate missing
thresholds and clearance preferences from the V2 Core defaults. Historical run
configurations retain their saved policy values; the retired global threshold is
decoded only when present. A legacy value of `None` keeps centering disabled.
The old global threshold of 20 maps to 10 remaining units; custom numeric legacy
thresholds convert approximately by subtracting the configured cased opening
width and clamping at zero. Explicit policy placement preferences remain intact.

## Direct Python use

Run this code from a workspace script using
`python -m fpg_lab workspace v2 scripts.<module>`. Call `generate` with
in-memory dictionaries. This example reads the bundled
files to provide concrete inputs. The generation call itself does not read or
write them, initialize storage or start a server.

```python
from pathlib import Path
from fpg_lab.foundation.configuration import read_config
from experiments.p_series.p03a import generate
from experiments.p_series.p03a.configuration import default_profile
import experiments.p_series.p03a as p03a

root = Path(p03a.__file__).parent
requirements = read_config(root / "requirements.average.toml")
configuration = default_profile()
result = generate(
    requirements, configuration, hallway_mode="fixed", hallway_count=2,
    refinement_rounds=1, refinement_choice="a", random_seed=42,
    initial_time_limit=30, collect_diagnostics=True,
)
print(result["status"], result.get("error"))
print(result.get("floor_plan"), result.get("evaluation"))
print(result.get("evaluation_status"), result.get("opening_status"))
print(result["preprocessing_duration_ms"], result["duration_ms"])
for stage in result.get("stages", []):
    print(stage["name"], stage["duration_ms"])
```

Additional settings include `hallway_min`, `hallway_max`,
`retry_until_feasible` and `maximum_attempts`. The returned dictionary includes
the resolved `snapshot`, attempts, stage documents, available Core floor plan,
evaluation and error information. `evaluation_duration_ms` is available in the
case under `result["cases"]` when evaluation ran. An optional `progress`
callback receives keyword arguments `cases`, `status` and `error` at execution
checkpoints. `collect_diagnostics` defaults to false.

Pass `hint_points={"room_id": (x, y)}` to supply advisory room-centre hints
in project units. Room IDs must appear in the prepared specification and
coordinates must lie within the floor. Hints use Core's candidate seed without
position or size restrictions. The supplied configuration still controls hard
zoning. Disable its `room_zoning` constraint for unconstrained hints.
The bundled default profile enables hard zoning. Zoning and hints can be used
together, and zoning remains a hard constraint. To discover valid IDs before
supplying hints, call `pipeline.prepare_generation(requirements, configuration,
hallway_count=2)` and inspect the `id` fields in
`snapshot["input"]["specification"]["rooms"]`. Use the same hallway settings
for preparation and generation. Coordinates use x increasing rightward and y
increasing from front to back.

Nonempty hints select the candidate-hints seed policy for the initial solve.
An incompatible configured seed source or a required candidate seed without
points produces `invalid_input`. The hint mapping is stored in the returned
snapshot.

Pass a `threading.Event` as `cancel_event` and call its `set()` method from
another thread to request cancellation. Cancellation is cooperative between
stages and attempts. A running solver continues until it returns or reaches its
configured limit. Available geometry is retained in the result.

Headless `status` values are `completed`, `unsuccessful`, `partial`,
`invalid_input`, `failed`, and `cancelled`. Inspect `error`,
`evaluation_status`, `evaluation_error`, `opening_status`, and
`opening_error` for details. A completed evaluation can itself be invalid.
Partial and cancelled results may contain usable geometry without completed
evaluation. Initial infeasibility and an unsolved solver result with status
`unknown` produce `unsuccessful`. Inspect `attempts` for the solver status.
Each result has an `execution_id` and total duration. The floor plan,
evaluation, stage collections and snapshot use `None` or empty collections
when unavailable. Use `result.get("error")` to inspect failure details.
Headless execution does not persist runs.
P03A emits records through the `experiments.p_series.p03a.pipeline` logger. Consumers
configure handlers and levels.

## Inherited design references

P03A inherits the design described in MA1's [generation rationale](../../../../../docs/experiments/ma1-generation.md),
[wall-extension rationale](../../../../../docs/experiments/ma1-post-processing.md) and
[evaluation policy](../../../../../docs/experiments/ma1-evaluation.md). These are
inherited design references. P03A's own configuration and implementation govern
its current behavior. Active saved profiles receive missing post-processing
processors from the bundled defaults; historical run snapshots are unchanged.

## Manual verification in Test Mode

From the Lab checkout, run `python -m fpg_lab workspace v2 core-path` and
confirm that the path points to `workspaces/v2/core/fpg_core`. Start P-03-A
with `python -m fpg_lab run v2/p03a` and open the local URL printed by the CLI.

1. Select the **Average** preset and the **research-default** profile. Select
   solver hallway mode with a range of 1 to 3, refinement A for one round,
   and a fixed seed. Run generation and inspect the attempt status.
2. For a feasible initial stage, confirm refinement uses only the room IDs
   selected by the initial solve. Inspect post-processing, openings, and
   evaluation. The main entrance should fit on the veranda?living boundary.
3. Check that critical gates appear in the official evaluation and that
   supplementary diagnostics are reported separately. Try refinement B
   to inspect its tighter position tolerance.
4. Save a profile with a changed setting, reopen it, and verify the change
   survives while the rest of the effective configuration is available.
   If a stage is infeasible, run its diagnostics and check that the
   reported groups use the Core constraint names.
