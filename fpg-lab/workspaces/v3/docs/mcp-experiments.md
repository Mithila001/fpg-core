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

Run from `fpg-lab/workspaces/v3` so Python can import the workspace's
`infrastructure` package:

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

## Experiment records

The default output is
`fpg-lab/data/v3/mcp-experiments/<experiment-id>/`, inside Lab's ignored
generated `data/` tree. Each experiment has:

- `experiment.json`: atomically replaced current record, including schema
  version, experiment ID, creation time, trusted configuration provenance,
  execution configuration, current status, elapsed time, ordered evaluations,
  candidate geometry, best-candidate reference, target-achieved flag,
  valid-candidate count and valid-score availability count.
- `activity.jsonl`: append-only structured activity events with UTC timestamp,
  elapsed time, event name, operation status, and available capability/duration
  details. Ordinary assistance request and response bodies are not logged.

Each admitted `evaluate_candidate` submission gets an evaluation sequence, even
when malformed. Parseable geometry is stored by candidate fingerprint in
`candidate_geometry`; repeated identical geometry points to the same geometry
entry while each evaluation remains a separate ordered record. Entries retain
the submission time, elapsed time, outcome, evaluator response, evaluation ID,
validity, official score availability and evaluation provenance. Malformed
submissions retain an error entry without fabricated geometry. Assistance and
evaluation-detail calls do not add candidate history. Writes happen during the
run, so earlier records remain available after interruption or process failure.

The `best_candidate` field references the highest official score among valid
candidates with available scores. Equal scores keep the earlier evaluation
sequence. Invalid and undetermined candidates cannot become best. Valid
candidates without a score are counted separately; no score is invented. A
zero valid-candidate count means no valid candidate was achieved; a positive
count with no best score reports valid candidates whose official scores were
unavailable. The record's `status` can be `active`, `completed`, `budget_exhausted`, `interrupted`
or `failed`. A graceful shutdown records interruption; a hard process termination
can leave the last persisted status as `active`, but does not remove prior
candidate records. Phase 2 can read these JSON files without importing the MCP
SDK.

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

