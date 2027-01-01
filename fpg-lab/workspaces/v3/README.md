# Workspace V3

V3 is an independent floor-plan evaluation workspace. It does not import or
package FPG Core. Its reusable evaluation code is in
`infrastructure/evaluation`; T-04-A owns its dashboard UI, CLI, default inputs
and fixtures. Open T-04-A from the FPG Lab dashboard, or use its headless CLI
through `python -m fpg_lab run v3/t04a --help`.

The default T-04-A UI is the AI Experiment Manager: prepare MCP host
configuration, browse recorded runs, and inspect a selected run in its
canvas-first workspace. The manual evaluator remains available via its
secondary link and lets users edit trusted requirements, submit candidate JSON,
preview the submitted polygons and openings, and inspect the structured
evaluation. The Full and Average TOML presets remain trusted input; the
candidate cannot change the active policy. The UI uses the same V3 evaluator
and policy as the headless command.

Lengths use project units (10 units = 1 metre) and areas use square project
units (100 = 1 square metre). Coordinates increase rightward in X and toward
the back in Y. This is a geometric evaluator, not building-code certification.

The transport-independent AI communication contract and capabilities are
documented in [AI Communication Layer](docs/ai-communication.md).
The optional local MCP server and persistent design experiment records are
documented in [V3 MCP design experiments](docs/mcp-experiments.md).
The staged evaluator contract is documented in [Evaluation architecture](docs/evaluation-architecture.md).

