# Trials

See the [series guide](../../workspaces/v1/experiments/README.md) for scope and
identifiers, and the [catalogue](../EXPERIMENTS.md) for current experiments.
Keep implementation, settings and execution in the experiment directory.

V3 T-04-A is an independent, Core-free evaluator for externally supplied
floor-plan JSON. Its dashboard interface and CLI share trusted requirements,
policy validation, evaluation and report projections; it does not generate or
correct candidates. See the [T-04-A guide](../../workspaces/v3/experiments/t_series/t04a/README.md)
for accepted geometry, report fields, examples and current model limitations.

T-04-A also provides an experiment monitor for MCP-assisted design runs. The
monitor reads saved geometry, evaluation evidence, execution outcomes and
external interaction totals. See the [MCP experiment guide](../../workspaces/v3/docs/mcp-experiments.md)
for recording fields and their historical availability.
