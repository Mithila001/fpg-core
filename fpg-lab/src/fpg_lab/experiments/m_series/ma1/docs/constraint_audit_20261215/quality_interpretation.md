# Interpreting initial-layout quality evidence

## Scope

This analysis reads **29 completed initial-layout records** available at the time of the review, including 25 candidate comparisons and four controls/repeats. It is a development snapshot, not the final confirmation result or a recommendation of a winning formulation. `quality_component_analysis.json` retains result-file hashes, all weighted-component differences, common-target timings, and geometric measurements. `quality_analysis.py` reproduces the read-only calculations and performs no solver, refinement, post-processing, or opening-generation calls.

The control for case 108/seed19 is `repeat_108_s19_w1_baseline`, avoiding dependence on the earlier possibly overlapping control. All listed runs use one worker and the same 30-second solve limit. Models remain FEASIBLE, not globally proven optimal. Failed attempts remain represented.

The `dev_103_s19_w1_grouped` timing is also an exploratory measurement with
possible brief overlap and is excluded from the final acceptance summary.
Its recorded geometry and score-component examples remain valid observations.
The machine-readable quality file is refreshed as later runs finish; the
counts and tables in this document deliberately retain this earlier snapshot.
Use `results_summary.json` and the main README for completed confirmation and
transfer results.

## What can and cannot be concluded

An algebraically equivalent formulation preserves the available layouts, hard rules and the way those layouts are scored. That is meaningful evidence that capabilities were not deliberately removed. A clock-bounded search can nevertheless return a different layout, including one with worse values for some existing preferences. Equal weighted totals do not identify the same architecture; a lower weighted total is not a guarantee that every architectural dimension improved.

In this development snapshot, **16 of 25 candidates beat their matched control's final objective; all 16 worsen at least one other existing weighted component**. That is not evidence of a scoring bug: the objective deliberately trades preferences against each other. It does mean that “no quality loss anywhere” is unsupported. The correct statement is that the original model and objective are preserved, followed by the actual bounded-search quality measurements and their limitations.

The original-model pinned-layout checks verify accepted geometry and the best score the unchanged model gives it. They do not cover architectural preferences absent from that model, nor do they establish the diversity distribution over many requests and seeds. They also do not establish the final plan after subsequent transformations.

## Time to the control's final objective

These are solver callback wall times, excluding Python preparation/build. The target is the matched control's final reported penalty; lower is better. Controls can reach their final incumbent before the 30-second cap and then continue searching.

| Case/seed | Control record | Final target | First reached by control |
| --- | --- | ---: | ---: |
| 103, seed 19 | dev_103_s19_w1_baseline | 99.66 | 25.76 s |
| 103, seed 42 | dev_103_s42_w1_baseline | 148.51 | 29.80 s |
| 108, seed 19 | repeat_108_s19_w1_baseline | 265.34 | 29.59 s |

| Case/seed | Formulation | Status | Final penalty | First reached control's target |
| --- | --- | --- | ---: | ---: |
| 103/19 | soft:shared_wall_axis_best | FEASIBLE | 648.54 | Not reached |
| 103/19 | geometry:comparison_cache | FEASIBLE | 158.57 | Not reached |
| 103/19 | soft:shared_wall_grouped | FEASIBLE | 75.68 | 14.59 s |
| 103/19 | geometry:exposure_witness | FEASIBLE | 95.82 | 25.54 s |
| 103/19 | geometry:exposure_witness_all | FEASIBLE | 100.64 | Not reached |
| 103/42 | soft:shared_wall_axis_best | FEASIBLE | 42.29 | 12.22 s |
| 103/42 | geometry:comparison_cache | FEASIBLE | 65.96 | 7.61 s |
| 103/42 | hard:hard_cleanup | FEASIBLE | 42.90 | 7.22 s |
| 103/42 | soft:shared_wall_grouped | FEASIBLE | 102.16 | 19.84 s |
| 103/42 | hard:pairing_compact | FEASIBLE | 164.87 | Not reached |
| 103/42 | soft:ceil_both | FEASIBLE | 76.42 | 16.75 s |
| 103/42 | hard:route_hull | FEASIBLE | 86.89 | 9.99 s |
| 103/42 | geometry:exposure_witness | FEASIBLE | 112.17 | 14.56 s |
| 103/42 | geometry:exposure_witness_all | FEASIBLE | 154.19 | Not reached |
| 108/19 | soft:shared_wall_axis_best | FEASIBLE | 587.37 | Not reached |
| 108/19 | geometry:comparison_cache | FEASIBLE | 86.64 | 15.59 s |
| 108/19 | geometry:cumulative_redundancy | FEASIBLE | 717.38 | Not reached |
| 108/19 | hard:hard_cleanup | FEASIBLE | 276.13 | Not reached |
| 108/19 | soft:shared_wall_grouped | UNKNOWN | No plan | Not reached |
| 108/19 | hard:pairing_compact | FEASIBLE | 133.77 | 18.46 s |
| 108/19 | geometry:projection_compact_cached | FEASIBLE | 104.31 | 13.00 s |
| 108/19 | soft:ceil_both | FEASIBLE | 173.36 | 28.34 s |
| 108/19 | hard:route_hull | FEASIBLE | 136.38 | 21.39 s |
| 108/19 | geometry:exposure_witness | FEASIBLE | 126.25 | 29.89 s |
| 108/19 | geometry:exposure_witness_all | FEASIBLE | 107.23 | 29.36 s |

“Not reached” remains a failed common-target comparison; excluding those cases would exaggerate speed. A quick first feasible plan also need not meet the target: for example, the 103/seed19 axis variant first found a plan at 6.28 seconds yet finished at penalty 648.54, compared with the control's 99.66. Conversely, some variants reach the same modeled objective earlier. These are separate outcomes.

These targets are selected retrospectively from the controls. They are suitable for a matched experiment, but are not a ready-made production stopping policy for an unseen requirement set. The actual 30-second cap remains unchanged. Do not translate a common-target timing directly into a promised reduction in normal run duration without a validated stopping rule or a separately confirmed shorter-budget comparison.

## Concrete quality tradeoffs concealed by a total

The following numbers are weighted contributions in the same units as the total penalty. They come from each result's raw component multiplied by the unchanged effective weight; the differences reconcile exactly to the total change.

### Case 103, seed 19: grouped shared-wall formulation

Total penalty improves from **99.66 to 75.68**, but:

| Component | Control | Candidate | Interpretation |
| --- | ---: | ---: | --- |
| Bathroom depth | 66.90 | 19.26 | Large improvement dominates the total. |
| Fully shared walls | 6.22 | 28.12 | Worse wall-sharing preference. |
| Hallway efficiency | 8.95 | 13.41 | Worse configured hallway preference. |
| Room size relations | 0.54 | 0.78 | Slightly worse relative sizing. |
| Dead space | 17.05 | 14.11 | Better envelope-normalized gap. |

Direct geometry shows floor coverage falls from **82.95% to 80.09%**, while the unused fraction inside the room bounding envelope improves from **17.05% to 14.10%**. Both observations are consistent: the envelope also became smaller. Therefore “lower dead-space penalty means more of the allowed floor was filled” would be false.

The hallway-to-living area ratio increases from 0.394 to 0.486, and bedrooms with at least 10 units of hallway contact decrease from two to one. These contacts describe available geometric connection opportunities; they are not a claim about which future doors will be installed.

### Case 108, seed 19: comparison reuse

Total improves from **265.34 to 86.64**, largely through soft room relationships (100→0), bathroom depth (99.62→56.02), and shared walls (30.54→7.96). Room-size-relations contribution nevertheless increases slightly, 1.63→1.74. Independently measured bedroom area spread rises from **24.46% to 34.48%**. That spread is a diagnostic, not a newly imposed hard rule or an assertion that the user forbids it. It illustrates why a large total improvement still needs interpretation.

### Case 103, seed 42: hard-rule cleanup

Total improves from **148.51 to 42.90**, with better bathroom depth, hallway efficiency, sizing and wall sharing. Dead-space contribution worsens from **14.19 to 18.96**, and floor coverage decreases from **85.82% to 81.04%**. It remains above the unchanged 80% hard requirement. Calling this an all-components improvement would be inaccurate; calling it a better result under the existing weighted objective is accurate for this attempt.

## Independent geometry checks and an existing exposure-policy mismatch

All **28 solved layouts** in this snapshot were checked directly from their rectangles. None overlaps another room or extends outside the floor; all meet 80% area coverage. The minimum observed coverage is about 80.007%. This is supplementary to original-model validation, not a substitute for the full set of hard rules.

Public `directional_exposure` was then applied to the initial bathroom rectangles, accounting for blockers at any distance. Three candidate layouts expose positive-length front wall segments that are absent from their matched controls:

| Initial-layout result | Room | Outward-visible front length | Matched control |
| --- | --- | ---: | ---: |
| `dev_103_s19_w1_witness` | Ordinary bathroom 1 | 3 project units = 0.3 m | 0 |
| `dev_103_s42_w1_witness` | Attached bathroom 1 | 12 project units = 1.2 m | 0 |
| `dev_108_s19_w1_cleanup` | Attached bathroom 1 | 4 project units = 0.4 m | 0 |

This **does not show that the candidate weakened the original constraint**. The active solver configuration uses `bathroom_no_front_exposure` with `not_full_wall`: partial exposure is permitted. The current independent `ExteriorExposureComplianceEvaluator` uses a forbidden-exposure test where any outward-visible length greater than tolerance fails. The source/profile mismatch already exists. Different search trajectories can select different permitted geometries and reveal it.

Consequences:

- Original-model feasibility/equivalence evidence remains valid for these cases.
- A blanket claim of preserved architectural quality against the stricter no-front-exposure requirement would be invalid.
- These are **initial** rectangles. Later refinement and wall expansion can change visibility, so this analysis does not claim that the final processed plans fail or pass.
- No rule was changed and no failed measurement was discarded to make the optimization appear successful.

## Compact acceptance checks appropriate to this stage

A small non-opening report can support an initial-solver decision without redirecting the work toward opening generation:

1. **Structural and hard-model gate:** retain original-model pinned validation; independently check room IDs/presence, containment, non-overlap, dimension/area ranges, and required coverage. Treat UNKNOWN/crashed/no-plan attempts explicitly.
2. **Original weighted objective plus components:** report total and changes in sizing, wall sharing, hallway efficiency, dead space, depth, orientation and exposure. Do not invent a new equal-weight quality score merely for this experiment.
3. **A few geometric diagnostics:** floor coverage, room-envelope unused fraction, hallway-to-living area ratio, bedroom size spread, and actual outward-visible forbidden segments. These give the user interpretable changes without claiming to replace their evaluator.
4. **Connection opportunities and diversity:** retain the room-ID contact graph at the configured overlap threshold; compare distinct contact patterns across multiple seeds and requests. A contact is only an opportunity for a door, and a few different graphs do not certify the full diversity distribution.
5. **Keep initial and final evidence separate:** later refinement/post-processing can improve or worsen the measured geometry. Claim only the stage actually evaluated.

Public geometry-integrity, room-size, exposure, and living-space evaluators are relevant to initial rectangles when their settings are appropriate. The scoring context requires a specification consistent with the active optional hallway set; pass `flow.active_specification(...)` rather than treating intentionally absent candidates as missing required rooms.

Do not run the entire completed-plan evaluator on a plan with no doors and interpret its circulation/privacy failures as a solver regression. `WalkingNavigation` builds room transitions from actual openings; those opening-dependent metrics cannot be assessed from the current initial plan. This review deliberately did not generate openings or alter the pipeline to fill that gap.

## Claim discipline for the final report

Supported, if confirmed: “Equivalent constraint formulations were tested with unchanged rules and scoring. This formulation reached the original objective target earlier in these matched cases, with these failure rates and component tradeoffs.”

Not established by these development runs: “Every generated layout is equally good or better architecturally”; “first-feasible speedup is the whole generation speedup”; “a smaller model is always faster”; “different seeds guarantee preserved diversity”; or “the 2 GB deployment requirement is proven.”

A complete acceptance decision can preserve the existing modeled capabilities while acknowledging bounded-search variability and an existing policy/evaluator gap. These distinctions should not erase a measured formulation improvement, and they should not be hidden by it.

## Source references

- `quality_component_analysis.json`: exact source-result hashes, controls, timings, component arithmetic and direct geometry measurements.
- `quality_analysis.py`: read-only reproduction, public geometry helper, no solver calls.
- `src/fpg_core/floor_plan_solver/builder.py` and `constraints/base.py`: objective weights and scale.
- `src/fpg_core/floor_plan_scoring/evaluators/room_placement.py`: forbidden front-exposure metric versus current solver profile semantics.
- `src/fpg_core/geometry_analysis/exposure.py`: outward visibility calculation independent of solver encoding.
- `src/fpg_core/floor_plan_scoring/evaluators/geometry_integrity.py`, `room_size_consistency.py`, and `architectural.py`: applicable geometry/size/living metrics.
- `src/fpg_core/floor_plan_scoring/context.py`: all supplied specification rooms must be represented.
- `src/fpg_core/geometry_analysis/traffic.py`: walking transitions use actual openings.
