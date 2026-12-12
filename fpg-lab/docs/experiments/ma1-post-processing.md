# M-A-1 — Wall-extension design rationale

## Context and research question

CP-SAT produces a constraint-feasible rectangular layout, not necessarily a
clean architectural footprint. Earlier M-A-1 observations included narrow
recesses, enclosed gaps, small veranda/living-room projections and extensions
that consumed space without adding much functional value. Repeated additions
could also exceed the intended wall-distance limit.

This work targets the requirements-driven M-A-1 workflow: shared preprocessing,
room sizing categories, initial CP-SAT generation without Phase 1 hints and optional
refinement. Its newer hard relationship rules and special garage/veranda sizing
protections remain in force. Fully shared walls are a soft preference in M-A-1.

The research question is whether bounded geometric repair can rescue more
generated plans without another global solver run or sacrificing room usability.
The existing geometry analysis identifies pockets, recesses and exterior steps.
Repair classification must distinguish unacceptable geometry from legitimate
architectural offsets before deciding which rooms can absorb a target.

## Agreed repair principles

- **Repair only when needed.** Empty buildable space is not inherently a defect.
  Expansion must address a detected unacceptable region. Maximizing occupied
  area or enlarging rooms simply because space is available is not the objective.
- **Start from the target and its contacting walls.** Generated layouts vary in
  room count, placement, dimensions and neighboring geometry. Do not encode
  special rules for named rooms, fixed arrangements or illustrated examples.
- **Separate flexibility from suitability.** Room flexibility expresses available
  size headroom and the functional tolerance for modification. A living room is
  generally more adaptable than a bedroom, and a bedroom more adaptable than
  an attached bathroom. But the most flexible room may have an unsuitable
  contact wall; rank actual candidate geometry, not room type alone.
- **Protect the result, not only the addition.** An individually reasonable
  extension can become undesirable when combined with earlier extensions or
  when it makes the room too long, too wide or too irregular. Compare against the
  original solved room and assess the complete candidate before applying it.
- **Prefer simpler repairs.** A good single-room solution is preferable to
  unnecessarily dividing a target among several rooms. When no suitable single
  room resolves it, test bounded coordinated additions. Evaluate the combined
  result atomically: a partial fill can worsen a recess even when the complete
  joint repair eliminates it.
- **Be conservative.** A feasible solver output need not be recoverable by
  post-processing. Leave an unresolved problem rather than create unusable space,
  break hard relationships or introduce complex geometry. Final floor-plan
  scoring independently judges remaining defects; post-processing must not
  redefine scoring or make its own success equivalent to plan acceptance.

## Reasoning behind the shape policy

The discussion used schematic rooms A, B, C and D to isolate geometry rather than
represent realistic room dimensions:

| Example | Intended judgment |
| --- | --- |
| A / A-2, shallow target | A broad, shallow addition to C may work well. The same contact width becomes undesirable if the target extends much farther from C. A or B, or a combined A+B repair, may then be preferable. |
| B, open corner | A full-wall extension of B can retain a clean rectangle. A partial extension of A or C may be less suitable, depending on the resulting proportions. |
| C, enclosed pocket | All four neighboring rooms contact the target. A or C may be more suitable than B or D. Filling with one room is preferred if it is valid and produces a cleaner shape. |
| Individual protrusions | Narrow/deep projections, excessive additions and tiny useless bends should be rejected; a broad shallow addition can be acceptable. |
| Multiple extensions | Separated additions on one wall or deep central projections on opposing walls can make a room visually and functionally poor. Shallow central bends and simple full-wall extensions can be acceptable. |

These are qualitative test scenarios, not predetermined winners or numerical
fixtures. Actual room size limits, constraints and geometry decide the outcome.

For partial-wall additions, distinguish contact width, extension depth,
depth-to-width ratio, proportion of the original wall used, position on that
wall and total added area. Full-wall extensions are different because they can
preserve rectangular geometry. They still consume an extension allowance.

The agreed default is **at most two distinct geometric extensions per room**,
configurable for future trials. Consecutive additions that form one continuous
extension count once; a full-wall extension counts as one, and extensions on two
walls count as two. Distance and area limits are cumulative relative to the
original solved room, not reset after every accepted step.

Ordinary rooms should avoid tiny bends with little usable value. A minimum
partial depth around 4–5 project units (40–50 cm) was discussed as an initial
heuristic, not a construction standard. The current default is 5 units.
Hallways can accommodate smaller cleanup additions in principle, but their
usable circulation width and applicable hard constraints must remain protected.

M-A-1 deliberately permits up to **10% excess over configured maximum room area
and width** during protected repair. This is a configurable exception, not a
requirement to grow rooms or permission to waive other hard constraints.
The cumulative 35% growth cap, partial-wall coverage, protrusion ratios,
central-depth cap and room-type flexibility weights are initial experimental
choices rather than settled architectural rules.

## Current implementation boundary

The v7 wall-extension approach is a bounded local search over target-contained
rectangular additions. It assesses area headroom and type preference, then
checks each actual candidate against cumulative shape limits and independent
post-processing protections. It ranks valid candidates by defect reduction and shape quality,
with a cost for additional participating rooms. It considers pairs only as a
fallback where no single-room candidate resolves a target.

Isolated normal exterior offsets and acceptable shallow bays are not repair targets.
Only short inward shelves in crowded local clusters or small staircase offsets are
eligible, alongside pockets and unacceptable recesses. A committed transaction must
resolve its local target rather than merely reduce its area; acceptable outdoor space may
remain. Complex pockets and recesses are decomposed into rectangular sections.
Unacceptable recess arms are targeted separately from otherwise acceptable bays.
Shallow additions (at most 2 units deep and 10% of the current room area, with
the required attachment/depth ratio) receive micro-repair ranking, emphasizing
small impact and capacity use over general room preference. Normal additions
also account for their use of the receiving room's remaining area allowance.
Solver-constraint inheritance is removed; cumulative extension and room-specification checks remain unchanged. Search rotates among targets and eligible rooms, reserves opportunities
for joint repairs, and is bounded by 1000 evaluations per round and 4000 total.
This is intentionally not exhaustive. The search budget and sampled cuts may
miss a possible repair. Normal partial additions now require a depth/attachment-width ratio of at most
0.75, with 3-unit attachment and 1-unit depth minimums. Hallways have a dedicated
policy: original-width lengthwise extensions and perpendicular branches may
reach 50 units; wider attachments may reach 40 units in width and 10 in depth.
Narrower-than-corridor additions are rejected. The original corridor and existing
contacts remain protected. Solver hallway pair/contact restrictions are not inherited.
The ordinary 35% relative area growth cap does not apply to hallways.
MA1 upgrades v6 profiles to the v7 transformation marker without replacing their
numerical repair settings; older profiles adopt the current defaults. Historical
results are not rewritten. The separately discussed ideas of wall retraction, space redistribution,
and arbitrary multi-room moves are possible future directions, not capabilities
promised by v7. Do not relax independent geometric safeguards or
broaden the search solely to force every target to be repaired.

## What M-A-1 should reveal

Inspect the same run before and after post-processing. The Post Process view
should make it possible to see which rooms have capacity, the actual target and
contacting walls, which candidate additions were considered or rejected, and
which repairs were applied. The current candidate overlay is a bounded
diagnostic summary, not a complete search replay; flexibility is a heuristic,
not proof a wall can move. Prioritize correct repair behavior before polishing
visualizations.

Assess the experiment by the frequency and severity of remaining defects,
quality of resulting room shapes, preservation of required relationships,
cumulative extension sizes/counts and bounded execution cost. A no-change
result can be the correct outcome. Compare representative generated layouts
and preserve the run's effective configuration; tune thresholds based on
observations rather than fitting them to one screenshot.

For exact current behavior and API settings, see the
[Core post-processing contract](../../../docs/reference/floor_plan_post_processing.md).
The experiment's version-controlled settings live in
[configuration.default.json](../../fpg_lab/m_series/ma1/configuration.default.json).
