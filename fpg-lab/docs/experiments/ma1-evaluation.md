# M-A-1 — Final architectural quality evaluation

Evaluate the completed floor plan only after post-processing and successful
opening generation. Do not feed scores back into the solver or repair stage.
The active MA1 profile uses seven evaluators. Geometry integrity and enclosed
voids are validity gates with zero quality contribution. If a gate fails,
the plan is invalid, not a low-quality valid plan; the Evaluation tab shows
independent diagnostics where safe. Failed openings leave the geometry
available but no final quality score.

## Quality profile

| Evaluator | Weight | Initial policy |
| --- | ---: | --- |
| Exterior Shape Quality | 25 | Recess severity 35%, local wall-step complexity 30%, size-normalized turn count 20%, perimeter excess 15%. Shallow single recesses and ordinary L/U shapes are not automatic failures. Repeated features can collectively reduce the score. |
| Room Size Quality | 25 | Area compliance 40%, existing relative-size rules 60%; bedroom spread preference 50%, rather than 20%. Explicit specification ranges relax impossible relative preferences. |
| Room Relationship Quality | 15 | Existing proximity and clustering; kitchen/dining and living/dining preference 10 units, zero at 75 before bounded residential-span scaling. |
| Floor Traffic Quality | 25 | Route distance/detour 70%, private transit interference 30%. Reuse the same walking engine as E01A; normal hallway coverage and trips ending in a room are not penalized as unrelated transit. |
| Living Room Balance | 10 | Living area is preferably 12–35% of residential room area, excluding garage/veranda. Penalties ramp towards 4% and 65%, with specification-feasibility adjustment. |

All numbers are research starting points, not building regulations or
occupancy requirements. Lengths use 10 project units per metre; areas use
100 square units per square metre. Absent optional room types make affected
rules inapplicable rather than failures. Weights of applicable quality
evaluators are normalized. Other experiments keep their previous profiles.

## Inspection

The Evaluation view follows Openings. The right panel is dedicated to the
quality summary, evaluator selector, findings and rule details. Run management
remains on the other tabs; only legacy multi-case results retain case navigation
in Evaluation. The canvas toolbar can hide or restore all openings without
changing the stored plan or evaluation overlays. Select an evaluator in the
right panel.
Void and exterior views highlight measured regions and wall-step clusters.
Traffic provides a selectable route view, aggregate heatmap and room coverage
view. The remaining evaluators retain the ordinary plan canvas and show
measurements, scores, findings and rule details in the inspector. Traffic
coverage measures clearance-buffered preset trips, not people or furniture.
Heatmap resolution is bounded for large floor plans; exact polygon coverage
and transit scores are independent of heatmap cell resolution.

Evaluation settings belong to MA1's JSON profile. Active profiles adopt the new
scoring configuration once via `ma1.evaluation_version`; historical records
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
python -m pytest fpg_lab/m_series/ma1/tests/test_ma1_evaluation.py fpg_lab/m_series/ma1/tests/test_ma1_flow.py
```

Manual review: run MA1, confirm opening success, inspect all seven selectors,
switch traffic modes and verify that opening failures do not produce scores.
Calibrate thresholds using good, acceptable and poor reference plans.
