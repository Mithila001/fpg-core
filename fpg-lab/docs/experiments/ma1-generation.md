# M-A-1 — Generation and floor allocation

## Decisions

The initial CP-SAT stage may select a hallway inventory. Setup offers Fixed (all
specified hallways are required), Random range (seeded preprocessing selects an
exact count), and Solver range (preprocessing creates the maximum number of
candidates and CP-SAT selects a count within the range). All non-hallway rooms
remain required. Unselected halls have no physical geometry or area. Selected
IDs and their relationships are preserved for refinement, post-processing,
scoring and export. The Core profile field `hallway_count_range` defaults to
null (every supplied room is required); initial MA1 selection overrides it for
the run. Refinement profiles default to null; changing inventory during
refinement is a future research direction.

Hallways have 10–12 project-unit width and a minimum area of 120 square project
units. Small, medium and large use reference lengths 20, 30 and 50. Reference
areas are maximum width × reference length (240, 360, 600 units²), and the
total estimate multiplies by the prepared candidate count (the maximum count
in Solver range mode). The category's existing `maximum_length` configuration
key is retained, but it supplies reference values only.

The initial experiment applied each reference as a hard length limit and as an
individual room-area cap. Restrictive circulation geometry may contribute to
the failure to find feasible layouts within the time limit. New runs restore
the previous floor-area upper bound for each hallway's room specification and
do not inject a category-specific maximum length into either solver stage.
This allows fewer, longer hallways, within the existing width, minimum area,
relative span, adjacency and connectivity requirements. There is no new shared
hallway-area constraint or extra floor allocation. The estimates are recorded
for inspection only. The existing hallway efficiency objective is unchanged.
Post-processing retains its independent geometric policy.

Historical snapshots retain the previous area/length bounds for retry and
diagnostics. Create a fresh run to evaluate the reference-only policy.

## Area allocation and coverage

Sum only non-hallway minimum and maximum room areas. Add
`preprocessing.required_area_buffer` to both bounds, then add
`preprocessing.floor_area_buffer` to the maximum bound only. The new defaults
are 500 and 1000 square project units (5 and 10 m²), respectively. The largest
rectangle within these bounds and the land/aspect limitations is selected.
The buffers are general-purpose planning allowances, not reserved rectangles
or mandatory occupied hallway area. They do not depend on candidate count.
The shared Core preprocessing config preserves the legacy formula when the
required buffer is null, so other experiments retain their prior behavior.

`ma1.minimum_coverage_ratio` (default 0.8) is directly applied to initial
generation and refinement; actual occupied area includes selected hallways.
This replaces the former estimated average hallway area and percentage-point
reduction. A large buffer and high coverage can make the model infeasible,
even if all allowed rooms are at their maximum sizes. Coverage is not a
feasibility guarantee. No new pre-solve feasibility screening is performed.

The settings are deliberately independent and editable in MA1's local JSON
configuration. Existing active profiles migrate to the new sizing and budget
defaults, preserving unrelated settings; historical snapshots retain their
old inputs. Compare fixed, random and solver-selected runs with the same
requirements and configuration. Observe selected count, solver status,
coverage, room functionality and solving time, rather than treating fewer
hallways as intrinsically better.

## Solver exterior exposure policy

Initial generation and refinement require every bedroom, kitchen, bathroom and
attached bathroom to have at least one fully outward-visible wall. Partial
exposure alone does not satisfy this rule; no additional length minimum is
imposed. A fully outward-visible front wall is forbidden for normal and attached
bathrooms; a partially exposed front wall is permitted by this solver policy.
Kitchen full-front exposure is discouraged as a soft rule alongside the existing
kitchen rear exposure preference; both rules share the configured exposure
weight (default 10). The new rules reuse the pairwise full-wall predicate instead
of the more expensive continuous-segment search. Existing rear kitchen/hallway, veranda, garage and
conditional living-room hard requirements are unchanged. Active saved profiles
adopt the new rules while retaining unrelated settings and their soft exposure
weight; historical run snapshots are not migrated. These are solver-stage
policies, independent of post-processing and final evaluation.
