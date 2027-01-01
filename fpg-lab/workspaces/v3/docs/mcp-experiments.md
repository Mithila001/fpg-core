# V3 MCP design experiments

FPG V3 exposes its AI Communication Layer over a stable local stdio MCP
server. The server is independent of individual experiments. The host starts it
once; the AI selects a prepared experiment by ID. Candidate evaluation always
uses the canonical V3 evaluator.

## Stable MCP configuration

Install the optional MCP extra into the existing Lab Python environment when
needed (this change does not install dependencies). Run from `fpg-lab`:

```powershell
python -m pip install -e ".[mcp]"
```

The normal command is:

```powershell
python -m infrastructure.mcp_server
```

Run it with the V3 workspace as the current directory. The optional
`--recording-root PATH` selects a different storage root. FPG Lab also supports
`FPG_V3_MCP_RECORDING_ROOT`; MCP setup copies that resolved location into the
generated host entry. The default is `fpg-lab/data/v3/mcp-experiments`. Startup does not create records, load task
files, reserve an ID, or start an execution timer. Discovery works when the
recording root is empty.

Example Codex configuration, with machine-specific absolute paths:

```toml
[mcp_servers.fpg_v3]
command = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\.venv\\Scripts\\python.exe"
args = ["-m", "infrastructure.mcp_server"]
cwd = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\workspaces\\v3"
```

### One-time setup

1. Open FPG Lab.
2. Open **MCP setup** and copy the stable entry.
3. Add it to the external MCP host configuration.
4. Restart the host once.
5. In Codex, use `/mcp` to verify the connection and discovered tools.
6. Keep the entry for future experiments. The Lab cannot detect host
   connectivity; it does not show a connection indicator. The server uses
   stdio and sends logs to stderr.

## Lab workflow

### Each experiment

1. Choose a requirements preset or custom requirements path, evaluation policy,
   quality target and execution budgets in Experiment Manager.
2. Prepare the experiment. Lab validates trusted inputs and persists an
   immutable prepared record without starting a timer, MCP process, AI or
   evaluation.
3. Copy the experiment ID or short generation prompt from the success dialog.
4. Ask the external AI to generate a floor plan for that prepared ID.
5. Open the experiment monitor in Lab and observe its state and evaluations.

The external AI starts the run through MCP. The monitor detects the persisted
`prepared -> active` transition automatically. Execution time and budgets begin
at activation, not during preparation. The monitor initially shows trusted
configuration, full budgets, zero elapsed time and no candidate geometry.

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
)
record = prepare_experiment(config)
```

`prepare_experiment(config)` validates both documents and their compatibility,
records source provenance and SHA-256 fingerprints, then stores normalized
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
- `mcp_interactions.json`: lifetime counters for external MCP handler calls,
  created when an interaction can be associated with this experiment.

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
analyze_partial_candidate(experiment_id: str, candidate_document=None, candidate_reference=None, room_ids=None, room_pairs=None, topics=None, include_remaining_space=False)
get_opening_opportunities(experiment_id: str, candidate_document=None, candidate_reference=None, *, role: str, kind=None, room_ids=None, room_pairs=None, width=None, max_segments=128)
get_connectivity(experiment_id: str, candidate_document=None, candidate_reference=None)
evaluate_candidate(experiment_id: str, candidate_document=None, candidate_reference=None)
get_evaluation_details(experiment_id: str, evaluation_id: str, rule_ids=None, finding_refs=None, room_ids=None, opening_ids=None, domains=None, classification=None)
get_experiment_status(experiment_id: str)
complete_experiment(experiment_id: str, note=None)
terminate_experiment(experiment_id: str, reason: str)
```

The ID is checked on each call. An uninitialized, unknown, or wrong ID returns
a structured lifecycle error; it does not initialize a task or consume an
evaluation. Candidate document schema and underlying architectural operation
arguments remain unchanged. A successful direct candidate submission returns an
experiment-scoped immutable `candidate_reference`; use it for later candidate
tools while geometry is unchanged. Any changed geometry requires a new direct
submission and produces its own reference. Unknown, malformed, cross-experiment,
or conflicting document/reference inputs are rejected. References reuse retained
deduplicated geometry, not an editable design. Direct documents and retained
references go through the same candidate validation and evaluation path. An
evaluation allowance is consumed after candidate and reference validation,
when an evaluation submission is accepted for processing. A request rejected
before that point does not consume an allowance and is recorded as a rejected
capability interaction. Accepted evaluation submissions consume one allowance,
including reference submissions, even when evaluation later fails. Results are
never reused. Evaluation responses for the bound experiment include a top-level
`execution_status` snapshot after runtime accounting. It reports the updated
target and best-candidate state, budgets, and `completion_eligible`. The
evaluation's own execution status remains part of its result data.

An appropriate user request is simply:

> Generate a floor plan for FPG experiment exp-0042.

Server instructions tell the AI to start by ID, use the trusted task and
accepted format, submit independently designed complete candidates, use feedback,
and request completion only after the objective is achieved. Optional assistance
calls remain optional.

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
already-terminal records retain their state. Completion requires an accepted
candidate meeting the target; an unmet target with remaining budget returns
`unavailable` with a completion decision and status summary, leaving the run
active and its claim held. A genuine blocker can be reported using
`terminate_experiment` with a nonempty reason, producing an interrupted outcome.
Budget exhaustion remains terminal, even if the final evaluation reaches the
target. Reaching the target does not itself complete an active experiment.
Terminal operations do not rewrite the original outcome. A hard termination may
leave the last durable state active and its ownership marker in place.

The lifecycle is `prepared -> active -> completed | budget_exhausted |
interrupted | failed`. Candidate deduplication and detailed evidence remain
available. New evaluation records retain the evaluator's stage results,
acceptance status, raw functional score and combined final score. The best
candidate is the architecturally accepted candidate with the highest available
combined final score; ties retain the first. If no accepted candidate has an
available final score, the first accepted candidate is retained until one does.
`best_valid_score` is a legacy
alias for that candidate's raw functional score, not its final score.

The configured `target_quality_score` measures raw functional quality. A
candidate achieves it only when the evaluator also reports architectural
acceptance. Target achievement can refer to a different candidate from the
best by final score. Status and configuration identify the target metric as
`raw_functional_score`. Historical records remain readable; missing acceptance
and final scores are unknown and are not inferred from historical quality.

## Experiment observability

The monitor and `ExperimentHistory.observability_summary()` expose a compact
summary of objective outcome, candidate exploration and external MCP usage.
The summary derives evaluation progression from retained evaluation records and
reads lifetime interaction counters from `mcp_interactions.json`. Historical
records without that file report interaction telemetry as unavailable. They do
not infer zero calls, payload bytes or reference usage.

Each MCP tool handler invocation for the session's matching experiment ID adds
one external interaction, including rejected requests that reach the handler.
Requests rejected by the SDK before dispatch or without a safely bound
experiment ID are outside this record.
Internal runtime operations performed during a handler, such as the task and
candidate-format retrieval performed by `start_experiment`, do not count as
separate external interactions. Activity events continue to describe runtime
operations independently. The aggregate records total calls, counts by
capability and outcome, successful/rejected/error counts, request and response
bytes, direct and reference-based candidate requests, repeated requests and
rejected completion attempts. `successful` counts `ok` and `partial`
responses. `rejected` counts invalid or resource-limited requests and
governance refusals. `errors` counts internal errors and handler exceptions.
The `unavailable` count covers ordinary unavailable responses. `by_outcome`
preserves the operation statuses, including unavailable governance refusals. Direct and reference
counts describe supplied inputs, including inputs on rejected calls.
Repetition counts describe
identical requests scoped to a capability and experiment. They do not indicate
whether a repeated request was wasteful. Exact fingerprint tracking is bounded
to 10,000 distinct requests per experiment session. Once a fingerprint must
be left untracked, `repetition_complete` is false and the repeated-request
count is a lower bound.

Request and response sizes are UTF-8 byte counts of compact, deterministic JSON
serialization of the handler arguments with defaults applied and the final
returned response. Request size is measured before a candidate reference is
expanded into retained geometry. A handler exception has zero returned
response bytes at this boundary. The values exclude MCP framing and transport
overhead, and do not measure model tokens. The lifetime aggregate survives
activity truncation. Each retained `mcp_interaction` activity entry includes
its outcome, duration, payload byte counts, and request fingerprint. Recording
errors are logged by the MCP server.

Evaluation records provide candidate progression and milestones.
`submitted_elapsed_seconds` records time from execution start to the
submission, while completed evaluation `elapsed_seconds` records time to
the result. The outer record's `target_achieved_elapsed_seconds` records the
first target-producing result. `rejected_completion_count` records runtime
governance rejections across the experiment independently of the MCP sidecar.
Elapsed intervals between submissions do not measure AI reasoning time.

## Transitional compatibility

The old CLI arguments `--experiment-id`, `--requirements`, `--policy`,
`--target-quality-score`, `--max-duration-seconds` and `--max-evaluations`
remain as a transitional fixed-session mode for existing configurations.
Replace an older experiment-specific host entry once with the stable entry
copied from **MCP setup**. The server still uses ID-based tools; older agents
that call tools without IDs need to be updated.

MCP instructions describe the operational contract for starting, retrieving
trusted task information, submitting candidates, observing feedback and
budgets, and completing a run. They do not guarantee that every AI model will
follow every instruction. The AI independently chooses its design and search
strategy; the evaluator independently validates and scores candidates.
