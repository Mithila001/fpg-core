# Implementation plan handoff guidance

Use this when preparing an implementation plan that another coding agent will
execute. The implementer may have a senior technical orchestrator coordinating
lower-cost execution workers. Write for engineering clarity and efficient
delegation, not for a particular model or number of agents.

- State the intended outcome, affected scope, constraints, and acceptance
  criteria. Distinguish required behaviour from optional approaches.
- Record established architectural decisions and trusted references.
  Avoid requiring the implementer to rediscover settled decisions.
- Identify meaningful work boundaries, dependencies, and shared contracts
  so implementation, integration, corrections, and verification can be
  delegated independently where practical.
- Specify important behavioural checks and expected acceptance evidence.
  Consolidate verification at appropriate boundaries and avoid redundant
  checks or exhaustive searches.
- Leave routine implementation decisions and execution strategy to the
  implementing agents. Avoid rigid task assignments, agent counts,
  tool sequences, or retry quotas.
- Define the complete authorized scope and approval requirements for
  changes, commits, and subsequent phases. Require explicit reporting
  of unresolved limitations.

A useful plan enables continuous delegation and evidence-based acceptance
without becoming a rigid execution script.