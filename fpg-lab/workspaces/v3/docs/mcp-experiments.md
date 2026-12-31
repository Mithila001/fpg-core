# V3 MCP design experiments

FPG V3 exposes its AI Communication Layer over a stable local stdio MCP
server. The server is independent of individual experiments. The host starts it
once; the AI selects a prepared experiment by ID. Candidate evaluation always
uses the canonical V3 evaluator.

## Stable MCP configuration

Install the optional MCP extra into the existing Lab Python environment when
needed (this change does not install dependencies):

```powershell
python -m pip install -e "fpg-lab[mcp]"
```

The normal command is:

```powershell
python -m infrastructure.mcp_server
```

Run it with the V3 workspace as the current directory. The optional
`--recording-root PATH` selects a different storage root. The default is
`fpg-lab/data/v3/mcp-experiments`. Startup does not create records, load task
files, reserve an ID, or start an execution timer. Discovery works when the
recording root is empty.

Example Codex configuration, with machine-specific absolute paths:

```toml
[mcp_servers.fpg_v3]
command = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\.venv\\Scripts\\python.exe"
args = ["-m", "infrastructure.mcp_server"]
cwd = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\workspaces\\v3"
```

Use `/mcp` to inspect connection and tool discovery. The server uses stdio;
logs go to stderr.

## Preparing an experiment

The Python preparation API uses the existing `ExperimentConfig` and trusted
requirements/policy loaders:

```python
from pathlib import Path
from infrastructure.experiment_runtime import ExperimentConfig
from infrastructure.experiment_preparation import prepare_experiment

config = ExperimentConfig(
    experiment_id="exp-0042",
    requirements_path=Path("experiments/t_series/t04a/requirements.default.toml"),
    policy_path=Path("experiments/t_series/t04a/configuration.default.toml"),
    target_quality_score=90,
    max_duration_seconds=1200,
    max_evaluations=30,
    recording_root=Path("data/v3/mcp-experiments"),
)
record = prepare_experiment(config)
```

`prepare_experiment(config)` validates both documents and their compatibility,
records source provenance and SHA-256 fingerprints, then stores byte-for-byte
trusted snapshots with the prepared record. Original source files can change
or disappear without changing the prepared task. Existing IDs are never
overwritten. `load_prepared_experiment(experiment_id, recording_root=None)`
revalidates snapshots and context identity and returns a `PreparedExperiment`
with `config`, `context`, `provenance` and `record` fields.

Storage is `<recording-root>/<experiment-id>/`:

- `experiment.json`: durable history record, initially `prepared`, with empty
  evaluations and geometry, no best candidate, zero elapsed time and full
  budgets.
- `trusted_inputs/requirements.json` or `.toml`: original requirements format.
- `trusted_inputs/policy.toml`: trusted policy source document.
- `activity.jsonl` and `evaluation_evidence/`: created during execution.

The existing history reader can list prepared records beside active and
historical runs. `prepared` is a pre-execution state; activation records a
separate `execution_started_at` and starts the monotonic timer exactly once.

## MCP tool surface

Every task-bound operation takes the active experiment ID. Start the run first:

```text
start_experiment(experiment_id: str)
get_task_context(experiment_id: str)
get_architectural_rules(experiment_id: str, rule_ids=None, topics=None, room_ids=None, room_types=None, classification=None)
get_quality_preferences(experiment_id: str, topics=None, room_ids=None, room_types=None)
get_candidate_format(experiment_id: str, detail="compact")
get_area_budget(experiment_id: str, targets=None)
get_room_dimensions(experiment_id: str, room_id: str, fixed_width=None, fixed_length=None, target_area=None, max_extent=None, detail="compact")
get_opening_requirements(experiment_id: str, roles=None, kinds=None, room_types=None, detail="compact")
analyze_partial_candidate(experiment_id: str, candidate_document: str, room_ids=None, room_pairs=None, topics=None, include_remaining_space=False)
get_opening_opportunities(experiment_id: str, candidate_document: str, role: str, kind=None, room_ids=None, room_pairs=None, width=None, max_segments=128)
get_connectivity(experiment_id: str, candidate_document: str)
evaluate_candidate(experiment_id: str, candidate_document: str)
get_evaluation_details(experiment_id: str, evaluation_id: str, rule_ids=None, finding_refs=None, room_ids=None, opening_ids=None, domains=None, classification=None)
get_experiment_status(experiment_id: str)
complete_experiment(experiment_id: str, note=None)
```

The ID is checked on each call. An uninitialized, unknown, or wrong ID returns
a structured lifecycle error; it does not initialize a task or consume an
evaluation. Candidate document schema and underlying architectural operation
arguments remain unchanged. Malformed candidate submissions still consume an
evaluation as before.

An appropriate user request is simply:

> Generate a floor plan for FPG experiment exp-0042.

Server instructions tell the AI to start by ID, use the trusted task and
accepted format, submit independently designed complete candidates, observe
budgets, and explicitly complete. Optional assistance calls remain optional.

## Lifecycle and ownership

One MCP process owns at most one active experiment. Repeating start for its
currently active ID returns the existing context and status without resetting
history or budgets. A different ID is rejected while that run is active. After
a terminal state, a different prepared experiment can start in the same MCP
process. A terminal experiment itself cannot restart.

An exclusive filesystem marker prevents a second MCP process from activating
the same prepared ID. The marker is taken before a second state validation and
before the prepared-to-active transition. Only the owning process writes the
active record. No stale marker is automatically stolen: after hard process
termination, the experiment may require a new ID. Persistent session resume
and stale-owner recovery are not implemented.

Graceful MCP shutdown interrupts an active session and releases its claim;
already-terminal records retain their state. Budget exhaustion remains
terminal, while explicit completion acknowledgement remains recorded. Reaching
the target score does not complete the experiment. A hard termination may
leave the last durable state active and its ownership marker in place.

The lifecycle is `prepared -> active -> completed | budget_exhausted |
interrupted | failed`. Evaluation history, candidate deduplication, best valid
score, target achievement and detailed evidence retain their existing
semantics. Older records remain readable by `ExperimentHistory`.

## Transitional compatibility and Lab integration

The old CLI arguments `--experiment-id`, `--requirements`, `--policy`,
`--target-quality-score`, `--max-duration-seconds` and `--max-evaluations`
remain as a transitional fixed-session mode for existing manager-generated
configurations. They are not needed in normal stable mode. In this mode the
server still uses the new tools and they require an explicit experiment ID;
older agents that call tools without IDs need to be updated.

Experiment Manager UI integration is pending the next implementation phase.
This backend API is ready for that work; the current manager's generated
configuration and UI flow have not been migrated in this phase.
