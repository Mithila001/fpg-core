# Implementation plan handoff guidance

Use this when preparing an implementation plan that another coding agent will
execute. The implementer may have a senior technical orchestrator coordinating
lower-cost execution workers. Write for **engineering clarity**, not for a
particular model or number of agents.

- State the intended outcome, affected scope, constraints, and completion
  criteria; distinguish required behaviour from optional approaches.
- Record consequential architectural decisions and trusted references already
  established. Do not ask the implementer to rediscover settled decisions.
- Describe dependencies and safe work boundaries where they matter. Allow the
  orchestrator to choose sequential or parallel delegation based on actual
  code coupling and cost.
- Make verification observable: specify important behavioural cases, existing
  checks or commands when known, and what evidence establishes acceptance.
  Avoid prescribing redundant checks or exhaustive searches.
- Leave ordinary implementation details to the workers. Avoid speculative
  file-by-file assignments, rigid agent counts, tool sequences, or retry quotas.
- Define the complete authorized scope and whether approval is needed before
  changes, commits, or later phases. Require reporting of unresolved limitations
  rather than silently calling partial work complete.

A useful plan equips an orchestrator to make small, well-scoped assignments
without turning the plan into a rigid execution script.
