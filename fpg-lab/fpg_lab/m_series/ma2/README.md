# M-A-2 — Hint-free flagship solver workspace

Requirements → shared preprocessing → CP-SAT → optional refinement →
post-processing → opening generation → final architectural evaluation. Phase 1 is absent: no hint-map input, candidate
search, candidate circulation or candidate scoring. E-02-A remains unchanged.

## Setup

From the Lab environment: `python -m fpg_lab.m_series.ma2` (default port 8082).
Choose a local requirements preset (Full by default, or Average), edit it in the
requirements editor, select one house size (Small, Medium or Large), and use
Save, New or Delete to manage presets. The size selector applies to all requested
rooms, including the hallway reference-length category; required room IDs, names
and composition stay unchanged. Reset restores the selected saved request.
Select Fixed, Random range, or Solver range (1–10 hallways). Random selection
occurs before preprocessing; Solver range supplies the maximum candidate count
and lets CP-SAT choose the active count. The selected IDs are preserved during
refinement by default. The seed, requirements, candidate specification and
effective profiles are snapshotted. Retry uses the snapshot.

Default floor aspect ratios are 1:1, 4:3, 3:2, 9:16 and 16:9. Existing active
profiles receive the two new ratios on upgrade; historical run snapshots retain
their original settings.

Local profile settings include 10–12 unit hallway width, 20-unit shared hallway
wall limit, 30-unit garage/veranda front setback, conditional living exposure
(minimum of 40 units and frontal wall length), soft fully shared walls (weight 1)
and disabled room center line. M-A-2 owns the hardcoded kitchen/dining and
one-intermediate-hallway connectivity rules; the shared default registry is not
changed for existing hard constraint behavior.

Every bathroom and attached bathroom must have one complete wall exposed toward
the generation boundary during initial solving and refinement. A clear path
through empty space qualifies; boundary contact is not required. Active profiles
adopt these rules on upgrade; historical run snapshots keep their original rules.
No outward-visible front-facing segment is allowed for either bathroom type,
including recessed walls; active saved profiles adopt this rule on loading.
Post-processing can change the resulting exposure.

Hallway reference lengths are 20, 30 and 50 units for small, medium and large
houses. The existing configuration key `maximum_length` in each size category
is retained for compatibility, but its value is an estimate, not a solver
constraint. The preview shows the reference area per candidate and the total
reference area, derived from length × maximum width × candidate count. Neither
the length nor the area estimate restricts actual hallway size or adds to the
floor budget. Width, minimum area and the existing hallway span constraints
remain in effect. Floor sizing excludes hallway candidates: `required_area_buffer` (500 units²) increases both
non-hallway area bounds and `floor_area_buffer` (1000 units²) increases only the
maximum. The largest allowed rectangle is selected. `ma1.minimum_coverage_ratio`
(default 0.8) directly controls occupied area in initial generation and refinement.
High coverage is not a proof of geometric feasibility.

See the [generation and allocation rationale](../../../docs/experiments/ma1-generation.md).

## Local data

- `configuration.default.json`: independent preprocessing, solver, post-processing,
  opening policies, scoring and M-A-2 coverage settings. `ma1.room_sizing` contains regular rooms
  (minimum width, aspect ratio and three area ranges) and special rooms (garage,
  veranda and hallway). Dimensions are in project units and areas in square units.
  Core's legacy room-size rows are generated on validation, not saved as duplicate
  settings. Where the minimum dimensions imply a larger area, the effective
  minimum is raised accordingly (e.g. small bathrooms: 225 rather than 200).
  The current sizing version derives bounds from the selected area range and
  minimum side/shape requirements. The M-A-2 constraint registry enforces the
  garage minimum length on Y and the veranda long/short aspect ratio in either
  orientation during initial generation and refinement. Front exposure and all
  placement rules remain unchanged. Post-processing uses the solved veranda's
  orientation for its existing expansion protection and checks the final special
  room dimensions. Existing wall-extension area/width tolerances remain in effect.
  Older run snapshots retain their original sizing and coverage inputs for
  retry and diagnostics, including any previously applied category limits.
  Start a fresh run to use the new reference-only policy.
  A veranda longer along Y must also have a fully exposed left or right side;
  front exposure remains required in both orientations. Wall extension protects
  that side exposure. For multiple verandas of mixed orientations, extension
  conservatively protects side exposure for all verandas.
  M-A-2 adds the optional `room_orientation` soft constraint with weight 4 in all
  solver stages: the veranda long side is preferred along X (parallel to the
  front), while perpendicular placement remains feasible. Set weight 0 to
  disable or `preferred_axis: y` to prefer the other orientation. Active local
  profiles receive the default preference if missing; explicit settings and
  historical run snapshots are preserved.
- `requirements.default.json` and `requirements.average.json`: initial Full and
  Average presets, seeded independently of the shared Lab template database.
- `data/state.json`: named requirements presets, profiles and setup controls; old local profiles are
  upgraded on read. Legacy presets resolve their previous majority size once;
  old profiles adopt the new generation defaults while retaining unrelated
  settings. A valid legacy minimum hallway area is retained. A copy of the
  state before the new generation migration is kept as
  `data/state.pre-generation-v3.json`. Historical run snapshots
  retain their original configuration and remain retryable. Legacy hint-map
  data is preserved but not used.
- `data/runs/<id>.zlib`: losslessly compressed JSON run snapshots and results.
  Each run is compressed independently with zlib. Earlier plain JSON run files
  are not read by this format.

No SQLite dependency. `data/state.json` is tracked by Git; run snapshots, migration
backups and other generated data remain ignored. The runtime uses atomic writes,
a process lock and bounded retries. Repeated attempts stop early for proven
infeasibility or an invalid model.

Run focused tests from the Lab environment:
```sh
python -m pytest fpg_lab/m_series/ma1/tests -q
```

## Solver outcomes and infeasibility analysis

The result workspace separates the run lifecycle status from the latest CP-SAT
outcome. Diagnostics lists each initial attempt and refinement outcome.
Choose Refinement A or B beside the refinement count; A is the default and the
selection is saved with the local setup and run snapshot. Every round uses the
selected profile. B starts as a copy of A with a 5-second limit and 10-unit
position tolerance; subsequent profile edits are independent. The profile editor
selects coordinate steps 1, 2 or 3 independently for initial, A and B. The
supplied profile uses 2, 1, 1; older profiles without the setting use 1. Grid units are scaled solver units;
the floor boundary is unchanged, so non-divisible far edges cannot be reached at
coarse steps and feasibility or coverage may decrease. This default is experimental
until matched performance and quality comparisons establish its effect.

Historical snapshots without a profile selection retain their original A-first,
B-grid-afterward behavior for retry and diagnostics.

For a successful initial solve, every requested refinement is attempted. An unsuccessful
refinement is skipped and the next round uses the latest successful layout;
post-processing, opening generation and scoring use that layout after all rounds finish.
The stage selector and Diagnostics identify applied and skipped refinements. For a
proven infeasible stage, open Diagnostics and select **Analyze** (default 30 s).
The operation reconstructs the saved request, effective stage profile, selected
hallway count, coverage and any refinement seed. It uses the same hard rules
with one worker and no soft objective. Results are stored beside the run in
local JSON, without changing the original snapshot or automatically relaxing
constraints. A sufficient conflicting set need not be minimal or unique.
An empty set indicates the always-enforced model; UNKNOWN is inconclusive.

Use the **Sound alerts** toggle on any run page to turn audio on or off. The choice
is kept for the current browser tab session, including page changes and refreshes;
it resets in a new session. A completed run plays a louder rising three-note
chime and a failed run plays a descending three-note tone. Terminated runs and
opening an already-finished run do not play a sound.

## Post Process inspection

Wall extension v8 discovers recesses broadly (`max_recess_ratio=0`), classifies required regions with `required_recess_ratio=0.75`, and tries full-wall availability then calculated flexibility in a greedy directional search. Optional recesses are displayed but not repaired by default; enable `repair_optional_recesses` to attempt them after required targets. Room protections and scoring settings are unchanged. Existing v6/v7 active profiles adopt the new classification settings while retaining tuned geometry limits. There is no old-search fallback.

The run workspace has a Post Process view with Before/After geometry, room flexibility, targets and contact walls, validated directional transactions and applied repairs. The measurements come from the saved wall-extension DEBUG trace; older runs may lack the new diagnostics. Room flexibility uses a labelled low/moderate/high scale out of 100, square metres for area and remaining allowance, and distinct states for disabled rooms, exhausted capacity and unavailable diagnostics. It measures expansion potential, not the probability of a valid repair; wall suitability and hard constraints are evaluated separately. The shipped M-A-2 default enables a 10% maximum size excess and two cumulative distinct extensions per room. Existing saved profiles retain their own values; edit or recreate the profile to adopt the new defaults.

For the reasons behind the repair strategy, geometric examples, agreed constraints
and experimental limits, see the [M-A-2 wall-extension design rationale](../../../docs/experiments/ma1-post-processing.md).

## Openings inspection

New runs automatically generate openings after successful geometric post-processing,
using the independent Core opening solver and the editable local
`ma1.opening_generation` section. Active local profiles acquire this section on
upgrade; old run snapshots without it remain geometry-only when retried.

The result tabs are Canvas, Scores, Post Process, Openings and Diagnostics.
Openings shows distinct door, bathroom, cased-passage, entrance and window
symbols, visibility filters, zoom/pan, opening inspection, stage duration,
room access, window counts and placement diagnostics. Copy floor plan from
this view retains the generated openings. No hinge side or door swing is
simulated.

Defaults: all doors except the front entrance are 8 units with 1 unit of
minimum clearance at each end (10-unit shared wall). Bathroom doors also
prefer 1-unit clearance. The front entrance remains 12 units with 1 unit
of minimum clearance at each end; initial and refinement geometry solvers
require at least 14 units of veranda–living room shared wall (or more if
the configured front entrance requires it). Cased openings allow 9–25 units
(target 15) with zero hard minimum clearance; the preferred clearance is
unchanged. Living–hallway and living–dining use cased passages. Other geometry
contact rules retain their existing minimums. Active profiles are migrated
once to `ma1.opening_generation_version: 3`; historical snapshots retain their
previous opening and geometry policies. The default `cased_opening_center_threshold`
is 20 units: cased openings prefer the center of a contiguous shared span at or
below that total length, and retain the configured wall-span preference above
it. Set the threshold to null to disable the override. The optional secondary
entrance prefers the rearward (+Y) end of a side wall when
`secondary_entrance_prefer_rear_end` is true. Both are soft position costs;
minimum clearances, access, window spacing and wall-side priorities are unchanged.
Secondary entrance is optional, with a
warning when omitted. Passage caps include exterior doors; dining rooms allow
one passage per continuous physical wall. Attached bathroom access is restricted
to bedrooms, not a specific bedroom identity.

Garage access is optional. A garage–living room opening remains eligible when
its wall meets the door policy, and the solver can omit it. A garage may be
disconnected from the interior when no opening is selected. Active profiles
remove garage from required access during the version 3 upgrade. It can be
added back to require a route to the garage through an eligible room.

Windows target two per ordinary eligible room, one per bathroom, with maximum
counts in the profile; the initial objective does not reward extras beyond the
target. Window groups occupy one eligible wall with at most one project unit
between consecutive windows; living rooms can use a shared
veranda wall, hallways require at least 50 units of continuous outside exposure,
and garages/verandas do not receive windows. Missing windows are soft quality
warnings, not a reason for infeasibility. Coverage takes precedence over
preferred counts and placement preferences, subject to all hard access rules.

The default `ma1.opening_generation.policy.require_living_hallway_connectivity`
is true. In addition to general room access, every hallway must have an actual
selected opening to a living room, or a selected opening to one other hallway
that connects directly to a living room. Dining rooms, kitchens, bedrooms and
other room types cannot act as intermediaries for this hard requirement.
Their ordinary door connections remain available, and a direct opening is not
mandatory when the one-intermediary hallway route exists. If no legal route is
possible, opening generation is infeasible; DEBUG diagnostics report hallways
without a candidate route. Existing active profiles acquire this setting;
historical snapshots and other Core profiles retain legacy behavior unless enabled.

The coverage objective also enables `prefer_living_dining_cased_opening`.
It prioritizes one direct living-room cased opening per dining room, when a
candidate can be selected within all hard rules, ahead of windows, optional
secondary entrances and passage economy. This preserves the direct connection
even when an indirect route is available. It does not make the model infeasible
when there is no qualifying shared wall or other hard rules prevent the opening.
Existing profiles acquire the preference, and explicit false disables it.

With `prefer_living_hallway_cased_opening_per_wall` enabled (the MA2 default),
each distinct contiguous shared wall segment between a living room and hallway
has its own cased-opening demand. This allows, for example, two openings to the
same L-shaped hallway on perpendicular living-room walls. At most one opening
is selected per segment; the normal one-connection-per-room-pair rule remains
for other pairs except dining-hallway. The coverage objective rewards these segments at the same
priority as the living-dining preference. Width, clearance, room opening caps
and existing hard accessibility constraints remain unchanged. If a segment
cannot fit an opening, or a hard rule prevents selecting all of them, the model
can still return a feasible layout.

MA2 also prefers hallway connections for bedrooms, kitchens, and bathrooms;
living-room connections remain available when needed. Kitchen-hallway and
dining-hallway connections use the cased-opening policy. The coverage objective
rewards a dining-hallway cased opening on each eligible physical dining wall,
including distinct walls shared with the same hallway. Dining rooms have no total
passage cap, but remain limited to one passage per physical wall. Active profiles
adopt these settings on loading; historical run snapshots retain their policies.

Opening status is separate from the geometry solver. The post-processed plan
is retained even if the opening model fails or times out, and the run can still
complete with a geometry-only score. A successful opening stage is scored
using the configured evaluators (including traffic if enabled). This makes
new final scores potentially different from geometry-only historical scores.
The opening solve is bounded by its local solver configuration (10 seconds
by default).

## Architectural evaluation

The Evaluation tab follows Openings and replaces Scores. See the [quality profile and inspection guide](../../../docs/experiments/ma1-evaluation.md). Evaluation is unavailable if openings fail; the completed geometry remains inspectable. Active profiles adopt the new evaluation defaults independently of their generation settings.

MA2 runs the configurable `veranda_expansion` processor before wall extension.
Active saved profiles gain this processor on loading; set its `enabled` field to
false to disable it. The Core post-processing reference describes its limits.

### Initial room zoning

The local profile enables hard room zoning for initial generation. The profile
editor can disable it while retaining its rules, or configure prohibited cells
for each room type in an oriented 3 by 3 grid. Defaults prohibit the back row
for veranda, garage and living room, and the front row for kitchen and both
bathroom types. Other types are unrestricted. Refinement does not apply zoning.
See the [Core solver contract](../../../../docs/reference/floor_plan_solver.md#room-zoning)
for center and boundary semantics.

## Headless generation

Pass in-memory requirements and configuration dictionaries to the shared pipeline. No storage or server is initialized.

```python
from fpg_lab.m_series.ma2 import generate

result = generate(requirements, configuration, random_seed=42)
print(result["status"], result.get("floor_plan"), result.get("evaluation"))
```

The result includes the prepared snapshot, attempts, stage results, timing and any error. Use `collect_diagnostics=True` for supplementary scoring diagnostics. Invalid inputs raise validation errors. Opening or scoring failures retain available geometry.
