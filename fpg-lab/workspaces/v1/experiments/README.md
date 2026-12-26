# Experiment series

| Series | Purpose | Identifier examples |
| --- | --- | --- |
| E | Focused exploration of one research question or technique. | E-01-A, e01a |
| P | Prototype integrating techniques into a workflow. | P-01-A, p01a |
| M | Main flagship implementation for rapid research and development. | M-A-1, ma1 |
| T | Substantial, independent trial of an approach. | T-01-A, t01a |
| L | Learning-based work, including reinforcement learning. | L-01-A, l01a |

Use a lowercase package directory for each identifier. Keep the experiment's
algorithm, entry points, documentation and configuration in that directory.
Put shared series values in its series directory when they are needed. Use
TOML for editable settings and presets. See the [configuration guide](../../../config/README.md).

The catalogue reads each experiment's TOML manifest. The manifest opts in to
UI registration. Historical E and P experiments are in the
[archive](../../../archive).
