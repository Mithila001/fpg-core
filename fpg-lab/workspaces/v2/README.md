# Workspace V2

V2 hosts [P-03-A](experiments/p_series/p03a/README.md), an independent copy of
MA2's generation and evaluation baseline. Its [manifest](workspace.toml)
records the official origin `1700e9a128b5ecaf615a20c6c3642231931a9da0`
(Core 0.2.0). The V2 Core hallway connectivity constraint also permits one
intermediate hallway between a hallway and its anchor, while each active
hallway must still connect directly to a destination room. The configured
room types and minimum shared-wall overlap apply to both connections.
The `aspect_ratio` hard constraint accepts `special_dimensions`, containing
`garage_minimum_length`, `veranda_ratio` (`min_ratio` and `max_ratio`, both
at least 1), and optional boolean `side_exposure`. The veranda ratio applies
to its longer and shorter sides in either orientation. When side exposure is
enabled, a vertically oriented veranda must expose a left or right side.

P03A keeps the MA2 profile document keys to preserve effective configuration.
V2 owns those documents and the compatible code that reads them. It has its
own local state and run history.

Use `prepare_refinement_request(spec, plan, config)` to seed refinement with
the solved plan and make its room inventory fixed. It removes unselected
hallways and their relationship references while retaining other room IDs.


The authoritative generation defaults live in
[`generation_defaults.toml`](core/fpg_core/generation_defaults.toml). Core
owns the preprocessing, solver, post-processing, opening and evaluation
profiles. P-03-A owns requirement presets, profile editing and persistence,
hallway selection modes, retries, refinement rounds, and result inspection.
See the [P-03-A manual verification procedure](experiments/p_series/p03a/README.md#manual-verification-in-test-mode).
