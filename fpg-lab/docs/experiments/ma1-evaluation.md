# M-A-1 — Final architectural quality evaluation

Evaluate the completed floor plan only after post-processing and successful
opening generation. Do not feed scores back into the solver or repair stage.
The active MA1 profile uses ten evaluators. Geometry integrity, enclosed
voids and exterior exposure compliance are validity gates with zero quality contribution. If a gate fails,
the plan is invalid, not a low-quality valid plan; the Evaluation tab shows
independent diagnostics where safe. Failed openings leave the geometry
available but no final quality score.

## Quality profile

| Evaluator | Weight | Initial policy |
| --- | ---: | --- |
| Exterior Shape Quality | 20 | Recess severity 35%, local wall-step complexity 30%, size-normalized turn count 20%, perimeter excess 15%. Shallow single recesses and ordinary L/U shapes are not automatic failures. Repeated features can collectively reduce the score. |
| Room Size Quality | 20 | Area compliance 40%, existing relative-size rules 60%; bedroom spread preference 50%, rather than 20%. Explicit specification ranges relax impossible relative preferences. |
| Room Relationship Quality | 10 | Existing proximity and clustering; kitchen/dining and living/dining preference 10 units, zero at 75 before bounded residential-span scaling. |
| Floor Traffic Quality | 15 | Walking distance 64%, detour 16%, hallway utilization 20%; existing private transit and coverage remain diagnostic measurements, not score contributions. Every living/bedroom pair and unique bedroom pair is evaluated; each bedroom without an attached bathroom selects its shortest reachable normal bathroom route. Bedroom pair preferred distance 80 units, zero distance score at 160. |
| Private Zone Quality | 10 | Every unique bedroom pair and every bedroom without an attached bathroom to its best normal bathroom. Minimize cumulative room penalties, then walking distance. Average all applicable private trips; unreachable trips score zero. |
| Space Allocation Quality | 10 | Living-room balance 60% (existing share policy); hallway/living area ratio 40% (100 at ≤50%, linearly to zero at 100%). |
| Room Placement Quality | 15 | Kitchen rear position 40%, dining exterior exposure 30%, bathroom front setback 30%. |

All numbers are research starting points, not building regulations or
occupancy requirements. Lengths use 10 project units per metre; areas use
100 square units per square metre. Absent optional room types make affected
rules inapplicable rather than failures. Weights of applicable quality
evaluators are normalized. Other experiments keep their previous profiles.

## Exterior compliance and placement

The new critical evaluator requires:

- At least one kitchen or hallway with 10 units of continuous rear exposure.
- Each bedroom and kitchen with 20 units of continuous exposure on any side.
- Each normal and attached bathroom with 10 units of continuous exposure on any side.
- No outward-visible front-facing wall of any bathroom, even a recessed wall.

Measure outward visibility using the existing directional exposure geometry;
disconnected wall lengths cannot be added to satisfy a minimum. No solver or
repair constraints are inherited or changed. A failed rule invalidates the plan
and safe functional diagnostics remain inspectable.

Room Placement Quality linearly scores the kitchen's backmost wall position
(100 at 50% of occupied footprint depth), dining's longest continuous exterior
segment (100 at 20 units), and each bathroom's front setback (100 at 20 units).
All thresholds are configurable. The kitchen and setback use the occupied
footprint bounds, not the maximum permitted floor rectangle.

Space Allocation retains the existing living-share score and adds the combined
physical hallway area relative to combined living area. Traffic hallway
utilization scores the proportion of physical hallway area used by at least
one selected traffic or enabled privacy path. Mere boundary contact is not
use; each traversed hallway is counted once regardless of the number of trips.
No applicable trips or no hallways make that sub-score inapplicable. Merged
hallways count once. This is simulated usage, not proof of real-world use.

## Private zone route policy

Both evaluators use the existing clearance-aware walking engine, including
its real two-room openings. Private paths may be longer than traffic paths.
A route starts at 100; charge each distinct intermediate room once, excluding
source and destination. Hallways are free, dining costs 15, living 30, other
rooms 35, and veranda 100. Clamp the cumulative penalty at 100. The three
nonzero adjustable room penalties must remain ordered. A path via veranda
always scores zero; a better alternative wins. If all paths score zero,
choose the shortest reachable path. For bathroom selection, choose the most
private reachable normal bathroom, then the shortest path. Attached bathrooms
are not destinations and bedrooms with an attached bathroom skip the normal
bathroom trip. If there are no eligible private trips, the evaluator is
not applicable.

The visibility graph uses nondominated room-penalty labels for privacy search,
with the ordinary shortest route as an upper bound. The result is optimal
among paths in that graph; furniture and occupancy are not simulated.

## Inspection

The Evaluation view follows Openings. The right panel separates critical
validation and functional quality, with rule selectors for exposure/placement,
position threshold and exposed-wall overlays, and a Hallways traffic mode. Run management
remains on the other tabs; only legacy multi-case results retain case navigation
in Evaluation. The canvas toolbar can hide or restore all openings without
changing the stored plan or evaluation overlays. Select an evaluator in the
right panel.
Void and exterior views highlight measured regions and wall-step clusters.
Inward Recess colors passing regions and sections green and violations pink;
its dashed entrance overlays, applied width and ratio limits, recess counts,
section measurements and findings appear in the existing inspector.
Traffic provides a selectable route view, aggregate heatmap and room coverage
view. Private Zone Quality uses its own route selector, privacy-colored paths
and per-trip room penalty breakdowns. The remaining evaluators retain the ordinary plan canvas and show
measurements, scores, findings and rule details in the inspector. Traffic
coverage measures clearance-buffered preset trips, not people or furniture.
Heatmap resolution is bounded for large floor plans; exact polygon coverage
and transit scores are independent of heatmap cell resolution.

Evaluation settings belong to MA1's JSON profile. The local configuration
editor exposes Inward Recess enablement, ratio, minimum width, shared nesting
and branching limit, and critical minimum passing score. Active profiles adopt
the new scoring configuration once via `ma1.evaluation_version` (now 4).
Version 1/2 profiles preserve existing tuned thresholds and enabled flags while
adopting the new default score allocation and sub-score weights; version 3
profiles retain other evaluator settings and receive the finalized inward
recess policy. Historical records
are not rescored automatically. Evaluation status, duration and diagnostics
are stored with the existing compressed run results.

## Verification

From the Core environment run:

```sh
python -m pytest tests/floor_plan_scoring
```

From the Lab environment in `fpg-lab/` run:

```sh
python -m scripts.verify_fpg_core
python -m fpg_lab workspace v1 test workspaces/v1/experiments/m_series/ma1/tests/test_ma1_evaluation.py workspaces/v1/experiments/m_series/ma1/tests/test_ma1_flow.py
```

Manual review: run MA1, confirm opening success, inspect all ten selectors,
switch traffic modes and verify that opening failures do not produce scores.
Calibrate thresholds using good, acceptable and poor reference plans.
