# V3 MCP design experiments

This V3 workspace can expose its existing AI Communication Layer over a local
stdio MCP server. The MCP adapter delegates to the existing communication
capabilities and canonical evaluator; it contains no plan generator. The server
loads a host-selected trusted requirements document and policy once at startup.
The MCP client cannot replace either input or adjust the experiment budgets.

## Environment and installation

Use the existing FPG Lab Python environment (Python 3.11 or newer); do not make a
separate environment for the workspace. From the `fpg-lab` directory, install
this optional extra into that environment:

```powershell
python -m pip install -e ".[mcp]"
```

The extra constrains the official `mcp` SDK to its v1 series because this server
uses the v1 `mcp.server.fastmcp.FastMCP` interface. No dependency is installed by
this repository change.

## Launch and host configuration

The MCP host normally launches this stdio command from its server configuration.
Do not start a separate server process for Codex to connect to. For one-off
command-line validation, run from `fpg-lab/workspaces/v3` so Python can import
the workspace's `infrastructure` package:

```powershell
python -m infrastructure.mcp_server --experiment-id living-plan-2026-01
```

The server communicates on stdin/stdout using MCP stdio. Application logs go to
stderr. The default trusted inputs are T-04-A's `requirements.default.toml` and
`configuration.default.toml`. Requirements also accept JSON. A custom policy is
a TOML file validated by the existing V3 policy loader.

Supported arguments:

| Argument | Default | Meaning |
| --- | --- | --- |
| `--experiment-id` | required | Unique letters, digits, `_` or `-`; an existing ID is never overwritten. |
| `--requirements` | T-04-A `requirements.default.toml` | Trusted JSON or TOML requirements document. Use `requirements.average.toml` for the shipped Average preset. |
| `--policy` | T-04-A `configuration.default.toml` | Trusted policy TOML; select another compatible policy file explicitly. |
| `--target-quality-score` | `90` | Score target from 0 through 100; validity target remains `valid`. |
| `--max-duration-seconds` | `1200` | Server-side design-operation time budget. |
| `--max-evaluations` | `30` | Maximum admitted full-candidate submissions. Malformed submissions count. |
| `--recording-root` | `fpg-lab/data/v3/mcp-experiments` | Parent directory for this experiment's records; relative custom paths resolve from the V3 working directory. |

For example, use the Average preset with a custom policy and tighter experiment
budget:

```powershell
python -m infrastructure.mcp_server `
  --experiment-id average-plan-2026-01 `
  --requirements experiments/t_series/t04a/requirements.average.toml `
  --policy experiments/t_series/t04a/configuration.default.toml `
  --target-quality-score 90 `
  --max-duration-seconds 1200 `
  --max-evaluations 30
```

The policy file path and its resolved profile ID/fingerprint are recorded at
startup. The requirements path and resulting task context ID are recorded too.
Use a new experiment ID for each run. An exhausted budget blocks later design
assistance and evaluation calls; evaluation details and experiment status remain
readable. The server does not terminate the external AI process.

## Codex stdio setup

Use the existing Lab interpreter and absolute paths. Add a server entry to the
user's Codex `config.toml` (the local host configuration is outside this
repository):

```toml
[mcp_servers.fpg_v3]
command = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\.venv\\Scripts\\python.exe"
args = ["-m", "infrastructure.mcp_server", "--experiment-id", "living-plan-2026-01", "--requirements", "experiments/t_series/t04a/requirements.default.toml", "--policy", "experiments/t_series/t04a/configuration.default.toml", "--max-duration-seconds", "1200", "--max-evaluations", "30"]
cwd = "F:\\OnGoinProject\\House Plane Generator Projects\\fpg-core\\fpg-lab\\workspaces\\v3"
```

Adjust the interpreter, requirements, policy and experiment ID for the machine
and run. Restart Codex after editing the MCP configuration. In Codex, use
`/mcp` to inspect the connection and available tools. `codex mcp list` can also
show the registered server. The server provides these AI Communication Layer
tools: `get_task_context`, `get_architectural_rules`, `get_quality_preferences`,
`get_candidate_format`, `get_opening_requirements`, `get_area_budget`,
`get_room_dimensions`, `analyze_partial_candidate`, `get_opening_opportunities`,
`get_connectivity`, `evaluate_candidate`, and `get_evaluation_details`, plus
`get_experiment_status` and `complete_experiment`.

A basic local check before configuring Codex is:

```powershell
Set-Location 'F:\OnGoinProject\House Plane Generator Projects\fpg-core\fpg-lab\workspaces\v3'
python -m infrastructure.mcp_server --help
```

For protocol discovery, install the optional extra first, configure the stdio
entry, restart Codex, then confirm `/mcp` lists the server and the tools above.
This repository has not verified a user's external Codex configuration.

MCP exposes these capabilities to the connected agent; it is not an operating
system permission boundary. A coding agent may still use filesystem access that
was independently granted by its host.

## Open the Lab experiment monitor

In a second PowerShell window, start the existing Lab UI from the repository's
`fpg-lab` directory:

```powershell
cd 'F:\OnGoinProject\House Plane Generator Projects\fpg-core\fpg-lab'
.\.venv\Scripts\python.exe -m fpg_lab
```

Open the printed Lab URL and the V3 T-04-A experiment. Its default page,
`/experiments/t04a` (also available at `/experiments/t04a/ai-experiments`),
is the AI Experiment Manager. Select a requirements preset or custom trusted
file, policy, unique ID, target and budgets, then choose **Prepare experiment**.
Copy the generated TOML entry into the external Codex host configuration and
restart Codex. The entry uses the Lab interpreter, V3 working directory and
the manager's actual recording root. Preparing does not start a server, write
host configuration or create an experiment record. The external host creates
the record when it starts the server.

Open the monitor immediately from the preparation dialog, or select a recorded
run from the live newest-first history. The dedicated route is
`/experiments/t04a/ai-experiments/<experiment-id>`. The monitor shows geometry,
candidate history, run overview and selected evaluation in a full-height dark
workspace. Evaluation details, original configuration and activity are
available in dialogs. The manual evaluator is available via a secondary link.
The Simulation mode remains unavailable until a synthetic driver is implemented.

The monitor reads the same `--recording-root` used by the MCP server.
For a custom root, set `FPG_V3_MCP_RECORDING_ROOT` for the Lab process to that
same directory. It polls persistent records once per second while an experiment
is active. A hard server termination can leave status as active; the monitor
reports the last recorded state and does not infer interruption from elapsed
time or a quiet activity log.

## Reusable design-agent initialization prompt

> Design a residential floor plan that satisfies the active trusted task and
> reaches the configured quality target if possible. First retrieve the active
> task context and candidate format through the FPG V3 MCP tools. Treat mandatory
> architectural requirements as constraints and quality preferences as goals.
> Explore arrangements freely; use area, dimension, partial-geometry, opening
> and connectivity assistance when useful, then evaluate complete candidates and
> revise based on the authoritative result. Keep each submission in the accepted
> candidate format. Check experiment status for remaining time and evaluations.
> Stop when the target is achieved, a budget is exhausted, or further improvement
> appears unlikely, then call `complete_experiment`. The server records every
> full evaluation, tracks progress and retains the best valid result; do not
> inspect or modify evaluator code, trusted requirements, policy files or
> experiment records, and do not manage snapshots or logs yourself.

## User acceptance sequence

1. In the Codex MCP entry, choose a new `--experiment-id` and the trusted
   `--requirements` and `--policy` paths. Keep those values fixed for this run.
2. Install the optional MCP extra into the existing Lab environment using the
   command above, then restart Codex so its configured stdio host launches the
   server.
3. Start Lab with `python -m fpg_lab` from `fpg-lab/` and open T-04-A.
   Select the new ID from the experiment history when the MCP host creates
   its record. Alternatively, prepare the server entry in the manager first
   and open the waiting monitor directly.
4. Start the external design-agent session in Codex and provide it the reusable
   initialization prompt above. The MCP host starts the server as needed; do
   not launch a second server by hand.
5. Observe submissions, pending/completed outcomes, official quality progress,
   and best-candidate changes in the Lab monitor. The monitor reads disk records
   and does not issue MCP calls or reevaluate plans.
6. After the agent finishes, inspect
   `fpg-lab/data/v3/mcp-experiments/<experiment-id>/experiment.json`. The
   `best_candidate.candidate_fingerprint` selects the geometry from
   `candidate_geometry`; `best_candidate` is empty when no scored valid result
   exists. Use the Lab history to inspect every evaluation and its evidence.

For a PowerShell view of the best reference and saved geometry:

```powershell
$record = Get-Content 'data/v3/mcp-experiments/<experiment-id>/experiment.json' -Raw | ConvertFrom-Json
$record.best_candidate
$record.candidate_geometry.($record.best_candidate.candidate_fingerprint)
```

## Experiment records

The default output is
`fpg-lab/data/v3/mcp-experiments/<experiment-id>/`, inside Lab's ignored
generated `data/` tree. Each experiment has:

- `experiment.json`: atomically replaced current record, including schema
  version, experiment ID, creation time, trusted configuration provenance,
  an immutable resolved requirements and policy snapshot for trusted local
  inspection, execution configuration, current status, elapsed time, ordered evaluations,
  candidate geometry, best-candidate reference, target-achieved flag,
  valid-candidate count and valid-score availability count. Activity is kept
  only in JSONL and is not duplicated in the rewritten current record.
- `activity.jsonl`: structured activity events with UTC timestamp,
  elapsed time, event name, operation status, and available capability/duration
  details. It is compacted to recent events after exceeding 1 MB, retaining at
  most 1,000 lines. Ordinary assistance request and response bodies are not logged.
- `evaluation_evidence/<evaluation-id>.json`: the original detailed result
  produced by the evaluator, atomically written and referenced by its evaluation
  entry. It is separate from compact AI feedback and is never reconstructed by
  reevaluating a candidate.

Each admitted `evaluate_candidate` submission gets an evaluation sequence, even
when malformed. Parseable geometry is stored by candidate fingerprint in
`candidate_geometry`; repeated identical geometry points to the same geometry
entry while each evaluation remains a separate ordered record. Canonical
candidate fingerprints use the evaluator's room/opening ordering; a submitted
document fingerprint is separately recorded when it differs. Entries retain
submission and completion timestamps, elapsed time, outcome, evaluator response, evaluation ID,
validity, official score availability and evaluation provenance. Malformed
submissions retain an error entry without fabricated geometry. Assistance and
evaluation-detail calls do not add candidate history. Writes happen during the
run, so earlier records remain available after interruption or process failure.

The Lab uses a read-only JSON/JSONL reader that does not import the MCP SDK. It
shows experiment selection, evaluation replay, the trusted boundary and front
orientation from that run's saved requirements, recorded feedback and detailed
evidence, official score progression and recent activity. Older Phase 1 records
remain readable; when a trusted requirements snapshot is missing, the monitor
labels that limitation instead of loading current requirements.

The `best_candidate` field references the highest official score among valid
candidates with available scores. Equal scores keep the earlier evaluation
sequence. Invalid and undetermined candidates cannot become best. Valid
candidates without a score are counted separately; no score is invented. A
zero valid-candidate count means no valid candidate was achieved; a positive
count with no best score reports valid candidates whose official scores were
unavailable. The record's `status` can be `active`, `completed`, `budget_exhausted`,
`interrupted` or `failed`. Budget exhaustion is terminal and retains its reason
even when the agent later acknowledges completion. The final elapsed duration is
frozen. A time budget blocks admission of subsequent operations; it does not
cancel an evaluation already running or stop the external agent. A graceful
shutdown records interruption; a hard process termination can leave the last
persisted status as `active`, but does not remove prior candidate records.

The architectural AI capabilities return the shared communication response
contract. Experiment-management capabilities use the same schema version,
capability identity, trusted context identity, operation status and structured
data envelope; their compact `data` contains lifecycle status rather than an
architectural evaluation result. The Lab reader remains independent of MCP.

## Troubleshooting

- If startup says the MCP SDK is missing, activate the existing Lab environment
  and run the optional-extra installation command above.
- If `infrastructure` cannot be imported, set the server `cwd` to
  `fpg-lab/workspaces/v3`, or launch after changing to that directory.
- If trusted input initialization fails, check the requirements extension
  (`.json` or `.toml`), policy TOML validity, and both paths relative to the
  configured working directory.
- If an experiment ID already exists, choose a new ID; records are not replaced.
- If Codex shows no tools, restart Codex, check the command/interpreter and
  working directory, and inspect the server's stderr output. MCP protocol
  messages use stdout and must not be mixed with application output.


