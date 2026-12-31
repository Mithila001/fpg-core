# Synthetic AI experiment driver (T-04-A)

**Status:** Deferred feature idea — not implemented.
**Recorded:** 2026-12-31.

## Purpose

Exercise the genuine V3 AI experiment workflow without requiring an external AI
agent. The driver is a repeatable integration-testing and live-monitoring aid,
not a floor plan generator or a simulation of architectural intelligence.

## Genuine workflow

The Lab Experiment Manager prepares trusted requirements (e.g. the Average
preset), policy, experiment ID, quality target and budgets. The user configures
an external MCP host such as Codex, which starts the server and initializes the
experiment. The AI retrieves task information, optionally uses design-assistance
tools, independently constructs room polygons and openings, submits complete
candidate documents, and uses evaluation feedback to improve subsequent plans.

The system supplies rules, processed area/dimension information, partial-plan
analysis, opening opportunities and connectivity analysis. It does not generate
the complete layout for the AI. The canonical evaluator determines validity and
quality; the experiment session handles budgets, history and best candidates.

## Agreed synthetic behavior

Use a predefined collection of complete floor plan candidate documents, containing
room coordinates, opening geometry and required identifiers. Submit them
sequentially, waiting for each genuine evaluation to finish before submitting
the next. A configurable delay between submissions would make live progress
observable.

```text
Pre-stored candidate documents
          |
Synthetic driver: load -> submit -> wait -> repeat
          |
ExperimentSession
          |
AI communication evaluation service
          |
Canonical evaluator
          |
Existing persistence -> Experiment Manager / Monitor
```

There is no candidate improvement, mutation, random search, feedback-driven
selection, architectural reasoning or simulated scoring. The driver does not
need to call design-assistance tools for its initial purpose.

## Candidate collection

Use one fixed, ordered collection of stored candidate documents per compatible
task. Existing fixtures and previously recorded AI candidates are potential
sources for populating that collection, not separate execution modes.

Include a mixture of valid and architecturally invalid plans, with different
quality levels where available. Malformed documents and undetermined outcomes
may be included as targeted coverage when suitable examples exist. Do not
fabricate expected scores or assume that a candidate retains its outcome under
different trusted requirements or policies.

The collection must correspond to the selected trusted task; otherwise
incompatibility may dominate the results. The exact storage format, collection
contents and task association remain to be decided.

## Integration direction

Prefer direct Python calls through the same ExperimentSession and AI
communication services used by MCP. An actual MCP client/server round trip is
not necessary for the initial goal; protocol testing is a separate concern.

Reuse the existing task context, evaluator, structured responses, budget
enforcement, best-candidate tracking, persistence and monitoring. Do not call
the canonical evaluator alone, since that would bypass experiment behavior.

Record an explicit participant/origin field to distinguish synthetic runs from
external AI runs. Preserve compatibility with existing recordings. Keep the
driver in Lab V3, separate from stable FPG Core functionality.

## Lifecycle and UI considerations

- Initialize a new genuine session with a unique experiment ID and trusted inputs.
- Submit stored candidates sequentially through the normal evaluation path.
- Respect terminal states and existing time/evaluation budgets. Malformed
  submissions also consume evaluation budget.
- Target achievement is recorded but does not automatically terminate the
  current session. The driver must explicitly complete or otherwise terminate
  according to the chosen run policy.
- On collection exhaustion, normally request explicit completion if still active.
- Run background work independently of page navigation; do not block the UI.
- Reuse the Experiment Manager's existing Simulation entry and the existing
  monitor, which polls persisted records approximately once per second.
- If stop is supported, use genuine session interruption semantics.

Exact delay defaults, target-stop policy, whether to repeat the collection,
pause/resume, speed controls and concurrency policy are deferred decisions.
Persistent resume after process restart is not required for the initial idea.

## Verification goals

Observe real candidate submissions, validity and quality results, best-candidate
selection, candidate geometry, history, activity, budget exhaustion and explicit
completion. Verify that the existing monitor updates during a run. Synthetic
runs should be clearly distinguishable from genuine AI runs.

## Implementation reference points

Relative to the V3 workspace:

- `infrastructure/experiment_runtime.py` — ExperimentSession and ExperimentConfig.
- `infrastructure/ai_communication/evaluation.py` — evaluate_candidate.
- `infrastructure/evaluation/contracts.py` — parse_candidate_json.
- `infrastructure/evaluation/engine.py` — canonical evaluate.
- `infrastructure/mcp_server/__init__.py` — existing session/service dispatch.
- `infrastructure/experiment_history.py` — read-only persisted history.
- `experiments/t_series/t04a/manager.py`, `monitor.py`, `ui.py` — UI and existing
  background evaluation pattern.
- `experiments/t_series/t04a/fixtures/` — valid_no_hallway, valid_l_shape and
  invalid_outside_boundary candidate examples.
- `docs/mcp-experiments.md` — genuine external AI workflow.

The December 31 investigation also identified a local recording named
`ai-average-002` with three evaluated candidates. Its availability is not
guaranteed across checkouts. Existing runtime and evaluation tests provide
additional reference cases.

## Resume this idea later

Reinspect the active implementation before coding. The original investigation
was static; alternate-task replay and runtime behavior were not tested. This
document preserves the agreed concept and suggested integration boundary,
not a finalized implementation specification.
