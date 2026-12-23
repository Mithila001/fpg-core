# Workspace V2

V2 hosts [P-03-A](experiments/p_series/p03a/README.md), an independent copy of
MA2's generation and evaluation baseline. Its [manifest](workspace.toml)
records the official origin `1700e9a128b5ecaf615a20c6c3642231931a9da0`
(Core 0.2.0). This initial Core source copy has no modifications.

P03A keeps the MA2 profile document keys to preserve effective configuration.
V2 owns those documents and the compatible code that reads them. It has its
own local state and run history.
