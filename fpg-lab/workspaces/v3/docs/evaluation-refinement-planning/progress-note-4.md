# Evaluation refinement — Progress note 4

## Scope and status

Records the agreed direction following review of all 27 existing functional evaluations. Builds on [progress note 1](progress-note-1.md), [progress note 2](progress-note-2.md), [progress note 3](progress-note-3.md) and the [existing rule catalog](existing-evaluation-info.md). Review baseline: v3 commit 4a4bfbb. This is planning, not an implementation specification; exact thresholds, rule IDs, scoring formulas and final rule counts remain to be finalized.

## Completed-plan evaluation rather than generation guidance

V3 receives a complete candidate floor plan, including its room geometry and openings, for evaluation. V2 also contains generation-oriented constraints and heuristics that must guide partially resolved layouts. Do not inherit those mechanisms automatically.

- Prefer direct measurements of completed geometry and navigable connections over predictive proxies wherever the necessary data exists.
- Derive actual footprint, exterior wall segments, frontmost and rearmost extents, room setbacks, opening associations and spatial relationships from the submitted candidate.
- Distinguish site-facing direction from occupied-footprint extent; do not infer road access solely from front placement.
- Retain useful V2 final-stage evaluation algorithms where they provide stronger analysis. Simplification must not reduce architectural guarantees.
- Remove generation-specific assumptions that have no independent value in completed-plan assessment.
- Recognize that a completed 2D plan still cannot establish properties requiring unavailable information, such as actual airflow, furniture layouts or vehicle turning conditions. Report limitations rather than claiming proof.

## Consolidate computational analysis

Use shared room geometry, footprint geometry, exterior exposure, opening geometry, navigation and spatial relationship analysis. Compute reusable facts once where practical, and apply stage-specific policy to those facts. Foundational validation gates architectural evaluation; critical evaluation gates functional scoring. Analysis must be safe for the validated inputs available at each stage.

Separate measurements from policy, scoring and reporting. Avoid duplicate calculations, conflicting geometric definitions and multiple substantial penalties for the same underlying deficiency. Preserve individual requirement results and actionable diagnostics even when mechanisms are consolidated. Prefer focused typed mechanisms over a universal rule language or unnecessary abstraction.

## Proposed functional responsibility mapping

All 27 existing functional rules are accounted for below. The approximately 13 responsibility groups are a consolidation direction, not a mandated number of evaluators, files or scores.

| Existing rules | Proposed responsibility | Direction |
|---|---|---|
| SH-01–04 | Room shape and usable space | Consolidate measurements; consider critical usability thresholds |
| SI-01–03, UT-03 | Room sizing and proportions | Consolidate configurable area and ratio requirements |
| FP-03–04 | Footprint complexity and compactness | Share geometry analysis; retain distinct turn and perimeter metrics where useful |
| FP-05 | Inward recess quality | Recover V2 analysis; share with FP-02 |
| UT-02, CI-07 | Circulation space efficiency | Replace weak area reference and improve unserved-area analysis |
| EX-03, PL-01–03 | Exterior exposure and room positioning | Restructure into explicit exposure and placement requirements |
| OP-08 | Daylight opening adequacy | Improve; distinguish window-width proxy from actual performance |
| OP-09 | Opening positioning quality | Share clearance measurements with critical opening rules |
| OP-10 | Redundant openings | Reconsider active scoring until reliable, useful analysis exists |
| OP-11 | Passage adequacy | Improve explicit applicability and coordinate with critical opening widths |
| OP-12 | Entrance positioning and accessibility | Split entrance placement from service-route evaluation |
| CI-06, CI-08 | Route efficiency and circulation behavior | Consolidate with configurable route requirements |
| RE-01–03 | Spatial relationships | Consolidate configurable relationships; prefer navigable routes for access-related objectives |

## Detailed refinement directions

### Room usability and sizing (DM)

Combine the minimum usable-region mechanism proposed in progress note 3 with aspect ratio, residual extensions and usable-area coverage analysis. A qualifying rectangle alone does not establish that the complete room is usable. Introduce justified critical limits for severe deficiencies, then use functional preferences to distinguish acceptable from excellent rooms. Do not penalize useful nonrectangular rooms merely for being nonrectangular. Treat short wall segments (SH-03) as supporting evidence rather than an automatic independent penalty unless a distinct benefit is demonstrated.

Consolidate absolute area preferences, relative area ratios and same-type size consistency where practical. Preserve requested size categories and mandatory area bounds. SI-01 has no default preferred bands; retain as opt-in rather than inventing preferences. Merge UT-03 into area allocation/proportion requirements. Avoid averages concealing individual unacceptable rooms.

### Footprint and recesses (FP)

Share actual perimeter length, turn counts, compactness and recess measurements. FP-03 and FP-04 measure distinct properties and need not be reduced to one metric merely to reduce rule count.

Recover V2 section-level inward recess analysis, including widths, depth ratios, nesting, branches and perpendicular recesses. Both critical FP-02 and functional FP-05 should consume the same reliable analysis. V3's simplified recess implementation and unenforced nesting limit are confirmed source-level regressions. Verify parity with representative completed geometry later; no runtime parity claim is made here.

### Exterior exposure and placement (EX)

Establish consistent authoritative geometry for actual exterior walls, continuous exposure, orientation, front/rear extents, setbacks and recesses. Use explicit room-type and directional applicability. Separate PL-03 bathroom setback and dining exposure into independent requirements using shared mechanisms. Rear exposure and rear-half placement are distinct properties. Review whether garage/veranda front placement and bathroom setback require critical limits. Do not confuse exterior exposure with effective daylight or ventilation.

### Openings (OP)

Share valid opening geometry, width, wall-end clearance and remaining-wall measurements across critical and functional rules. Preserve foundational opening integrity separately as agreed in progress note 3. OP-08 window width is a proxy, not proof of daylight or ventilation. OP-09 should not duplicate critical clearance analysis. OP-11 should apply only to intended passage relationships, not penalize required closable doors. Split OP-12 main entrance placement and secondary service-route convenience, integrating the latter with circulation analysis.

Reconsider OP-10 redundancy scoring: multiple openings can be useful alternative connections. Recommend removing it from active scoring until reliable discrimination and meaningful graded feedback are established; preserve diagnostic information where justified. The final disposition should be verified against actual behavior rather than assuming every candidate produces an uninformative score.

### Circulation (CI)

Use actual clearance-aware navigable routes, rather than geometric proximity, when the architectural objective is access or convenience. Integrate CI-06 walking distance/detour and CI-08 intermediate-room penalties with the configurable route mechanism from progress note 3. Preserve required route existence, privacy, destination selection and ensuite exemptions. Support critical maximum distances where justified and functional preferred distances using shared measurements.

Replace UT-02 hallway-to-living-area ratio with a meaningful circulation-space efficiency measure; select the denominator based on the actual architectural objective. Avoid rewarding oversized living rooms or removal of necessary hallways. Combine with CI-07 unserved hallway analysis where appropriate, improve handling of complex layouts, and consider critical limits for severe wasted branches. CI-08 is not a traffic congestion simulation.

### Spatial relationships (RE)

Consolidate RE-01–03 into explicit configurable relationship definitions. Prefer route evaluation for kitchen–dining access and similar convenience objectives; retain geometric proximity where proximity itself matters, such as grouping. Avoid double penalties for the same access deficiency. Pairwise proximity does not establish coherent public/private/service zoning. Coordinate garage and veranda relationships with placement, pedestrian access and vehicle-access requirements.

## Configuration and consistency

V3 already exposes many functional thresholds, weights and enablement settings, but architectural relationship semantics and several mandatory behaviors remain fixed in code. Expand meaningful configuration coverage consistently, without making foundational system invariants optional.

- Explicit opt-in applicability for room types, opening types, relationships and global scope.
- Configurable architectural minimum, maximum and preferred thresholds.
- Explicit relationship roles, target selection, cardinality, restrictions and conditional exemptions.
- Configurable weights, penalties and aggregation where appropriate; prevent critical failures from being compensated by functional scores.
- Strict validation of supported parameters and applicability, including detection of missing or unused settings.
- Trusted configuration remains separate from candidate-producer input.
- Share measurements across stages; avoid duplicate or contradictory policy definitions.

Continue the shared category vocabulary, naming, documentation and automated enforcement principles from progress note 3. Proposed consolidation remains SH/SI into DM, UT into FP and PL into EX, with stage independent of category. Preserve old-rule traceability during migration.

## Quality recovery and remaining coverage

| Priority | Concern |
|---|---|
| High | Recover V2 inward recess analysis |
| High | Strengthen actual opening clearance and circulation measurements |
| High | Prevent unusable individual rooms from being hidden by averages |
| Medium | Eliminate overlapping or low-value scoring mechanisms |
| Medium | Improve configuration coverage and consistency |
| Medium | Investigate ventilation, vehicle accessibility, traffic concentration and functional zoning |

These coverage gaps do not automatically justify additional rules. Assess the value, required inputs, reliability and computational cost before adding them. Ventilation, traffic congestion and coherent zoning are not comprehensively evaluated by the existing functional rules. Apart from the confirmed inward recess regression, the identified limitations are not all established V2-to-V3 regressions.

## Next steps

Consolidate the four progress notes into a final refinement specification before implementation. Resolve critical thresholds, stage scoring and inconclusive-result handling, exact category/ID migration, configuration contracts and the final disposition of low-value rules. Verify preservation of essential architectural requirements and evaluate representative acceptable and unacceptable completed plans.

The governing objective is fewer, stronger, configurable evaluation mechanisms, not fewer architectural guarantees. No evaluator code, configuration or runtime behavior is changed by this note.
