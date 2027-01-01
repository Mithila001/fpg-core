# Independent evaluation acceptance policy

**Status:** Proposed feature idea — not implemented.
**Recorded:** 2027-01-02.

## Motivation

A weighted overall score allows strong architectural dimensions to compensate for
weak ones. A recent AI-generated candidate reportedly scored 89.95 against a
target of 90 despite an irregular stepped footprint and questionable veranda
placement. The exact rule-level results have not been reproduced.

The objective is to prevent sufficiently poor performance in an important
architectural category from being masked by unrelated strengths.

## Proposed acceptance model

Preserve the existing foundational, critical and functional evaluation layers.
Separate measurement and optimization from acceptance:

- Foundational validity must be established.
- All applicable mandatory critical requirements must be satisfied.
- Each selected functional evaluation group must independently meet its trusted,
  configurable acceptance threshold.
- A candidate is sufficient only when all required acceptance conditions hold.

For example, with five required functional groups and a threshold of 90 for each,
four scores of 90 or higher and one score of 85 produce **4/5 groups passed —
insufficient quality**, regardless of the weighted overall score.

A candidate with insufficient functional quality is not necessarily
architecturally invalid. Preserve that distinction in feedback and history.
A threshold of 90 means at least 90, evaluated before display rounding.

## Feedback and optimization

Report each group's score, threshold, acceptance status and shortfall, alongside
the number of required groups passed and the overall acceptance outcome.
Retain numerical rule and group scores for improvement comparisons. An aggregate
score may remain useful for diagnostics or ranking, but must not override
independent acceptance conditions.

Disabled and genuinely non-applicable groups must be distinguished from blocked,
undetermined or failed evaluations. Missing required evidence must not silently
count as a pass.

## Configuration and integration

Acceptance thresholds and required group selection should belong to trusted
experiment policy, not AI-controlled candidate input. Preserve reproducibility
through the existing policy snapshot and provenance mechanisms.

Keep the evaluator responsible for measurement, the acceptance policy responsible
for sufficiency, and the AI harness responsible for exploration, feedback and
completion governance. A successful experiment must not be declared merely
because the AI elects to stop or an aggregate target is reached.

The existing evaluation categories are a starting point, not a finalized group
definition. Category thresholds do not prevent compensation between individual
rules within a category; important weaknesses may still require better
measurements, revised grouping or explicit mandatory requirements.

## Scope and open decisions

- Progressive, phase-by-phase evaluation and mandatory construction sequencing
  are deferred. Continue evaluating complete candidates and allow the AI to
  choose its own exploration strategy.
- Exact group membership, thresholds, applicability semantics, candidate ranking,
  budget-exhaustion outcomes and compatibility with existing experiment records
  remain to be designed.
- Footprint and veranda evaluation weaknesses warrant separate investigation and
  calibration; acceptance thresholds alone do not correct weak measurements.
- No evaluator, scoring configuration, MCP contract or runtime changes are
  authorized by this feature note.

The immediate next discussion focuses on the existing AI harness and its
communication interface. Acceptance policy implementation remains separate
until its design is agreed.
