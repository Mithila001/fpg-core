# Evaluation refinement — Progress note 3

## Scope and status

This note records the agreed design direction following the review of the original 21 critical evaluation rules. It builds on [progress-note-1.md](progress-note-1.md), [progress-note-2.md](progress-note-2.md), and the [existing rule catalog](existing-evaluation-info.md). Existing rule identifiers are used for traceability. Implementation remains deferred until the complete evaluation review is finished.

## Explicit evaluation applicability

Adopt explicit, opt-in applicability across foundational validation, critical evaluation and functional evaluation.

- Each rule declares what it evaluates, rather than relying on exclusions or implicit defaults.
- Undeclared targets do not become evaluation targets automatically, including newly introduced room types.
- Applicability belongs to the individual rule, not merely the source file or category.
- Declarations may describe room types, opening types, relationships, geometric features or the entire floor plan.
- Architectural applicability should be configurable where appropriate; foundational invariants remain fixed and explicitly universal where required.
- Missing or invalid applicability configuration must not silently become unrestricted applicability.
- A valid rule with no applicable targets returns not_applicable. Missing required entities or relationships must not be disguised as non-applicability.
- Evaluation targets and supporting analysis inputs are distinct: a kitchen–dining route may traverse other rooms without making those rooms independent targets of the rule.

| Scope | Example |
|---|---|
| Room-specific | Minimum usable dimensions for explicitly selected room types |
| Relationship-specific | Kitchen-to-dining accessibility with declared source, destination and intermediate-room restrictions |
| Floor-plan-wide | Footprint connectivity |

For relationships, declare the roles and conditions explicitly, including applicable source and destination types, permitted or prohibited intermediate types, and exemptions. Universal scope is an explicit declaration, not a fallback.

## Critical rule restructuring

### Opening integrity and architectural policy

Apply the system-integrity versus architectural-requirement distinction from progress note 2.

| Rule | Foundational responsibility | Critical responsibility |
|---|---|---|
| OP-01 | Opening type, role and ownership consistency | Architectural restrictions on opening usage |
| OP-02 | Valid opening geometry and wall association | None separately identified; move the rule to foundational |
| OP-04 | Prevention of conflicting or overlapping openings | Architectural minimum spacing |
| OP-05 | Valid opening connectivity semantics | Privacy and ensuite access restrictions |
| OP-06 | Unambiguous entrance designation, insofar as required by the system contract | Required entrance count and eligible room types |

Split mixed rules and consolidate their structural checks into coherent foundational opening responsibilities. Preserve diagnostics and avoid duplicate checks. The precise boundary of OP-06 remains to be resolved: determine whether multiple main entrance designations violate the domain contract or are merely architecturally unacceptable. Similarly, verify the exact structural versus policy boundary of each mixed opening rule during detailed design.

### Usable dimensions and hallway clearance

| Existing rule | Planned direction |
|---|---|
| DM-01 | Retain room area compliance |
| DM-02 | General minimum usable rectangular region |
| DM-03 | Consolidate garage minimum usable region into the general mechanism |
| DM-04 (veranda) | Consolidate veranda minimum usable region into the general mechanism |
| DM-04 (hallway) and CI-05 | Consolidate into one hallway clearance responsibility |

Use a shared configurable usable-region evaluation mechanism with explicit room-type applicability and dimensions, including asymmetric dimensions for garages. Hallway clearance remains distinct because continuous clearance is not equivalent to the existence of a qualifying rectangle. Preserve individual findings and relevant room-specific requirements.

DM-02 currently allows impractical extensions when a qualifying core exists. Review SH-01 through SH-04 (aspect ratio, residual extensions, short wall segments and usable-region coverage) during the functional review to determine whether critical thresholds are needed. Do not introduce redundant evaluators prematurely.

### FP-02: recover V2 inward recess capabilities

V3 is a regression relative to the more developed V2 recess analysis. V3 measures supported pockets primarily by entrance width and overall depth; its configured nesting limit is not enforced. Complex branched or multi-directional geometry is not handled with equivalent completeness.

| Capability | V2 | V3 |
|---|---|---|
| Overall recess width and depth | Supported | Supported for recognized pockets |
| Individual section measurements | Supported | Not equivalent |
| Nesting detection and limit enforcement | Supported | Limited detection; limit not enforced |
| Branch analysis | Supported | Limited |
| Perpendicular recess analysis | More developed | Limited |

Recover the V2 section-level geometric analysis, including section widths and depth ratios, nesting, branches and perpendicular recesses, adapting it to V3 contracts and diagnostics without introducing an unnecessary runtime dependency on V2. Review the shared recess analysis used by functional scoring as well. Establish parity through representative geometry cases later; source inspection is not proof of runtime equivalence.

### Configurable circulation requirements

CI-01 through CI-04 currently share navigation analysis but encode largely fixed architectural route families.

| Rule | Existing requirement |
|---|---|
| CI-01 | Main entrance to required rooms |
| CI-02 | Main entrance to communal rooms without private intermediates |
| CI-03 | Bedrooms and communal rooms to eligible bathrooms, including ensuite exemptions |
| CI-04 | Kitchen to dining without private intermediates |

Consolidate the mechanism toward explicitly configured route requirements using shared clearance-aware navigation analysis. Define source and destination roles, target selection/cardinality, intermediate-room restrictions, conditional exemptions and, where appropriate, maximum route distance. Retain separate requirement results and actionable findings. Preserve current architectural requirements, including ensuite exemptions and common bathroom availability; do not weaken them merely to simplify configuration.

The precise configuration schema and distance thresholds remain open. CI-04 currently requires reachability, not adjacency, a direct opening or a short route.

## Architectural coverage concerns to revisit

These limitations are not automatically defects or new critical rules. Cross-reference functional evaluations before deciding whether to add or promote requirements.

| Rule | Not guaranteed by current check |
|---|---|
| DM-03 | Vehicle approach, manoeuvrability and parking clearance |
| FP-01 | Distinction between accidental voids and intentional courtyards |
| UT-01 | Minimum land utilization |
| EX-01 | Actual daylight or ventilation effectiveness |
| EX-02 | Bathroom setback from the front |
| OP-06 | Convenient entrance positioning |
| OP-07 | Effectiveness of required openings |
| CI-01 | Privacy-compliant access to every room |
| CI-03 | Convenient bathroom accessibility |
| CI-04 | Kitchen–dining adjacency or reasonable route distance |

## Consistent categories and naming

Evaluation stage and category are independent dimensions.

- Stage determines execution order, gating and scoring consequences.
- Category describes the domain responsibility.
- The same category vocabulary applies across all three stages. For example, opening integrity and architectural opening requirements both belong to OP, even when evaluated in different stages.
- Avoid unnecessary categories and stage-specific synonyms.
- Rule identifiers must be globally unique; moving a rule between stages does not inherently require changing its identifier.
- Keep names concise, descriptive and consistent across implementation, configuration, documentation, reports and AI-facing feedback.

### Proposed shared category vocabulary

The direction is agreed; the exact category set and final identifier migration remain provisional until functional evaluation review is complete.

| Prefix | Category | Foundational | Critical | Functional |
|---|---|---|---|---|
| CT | Contract | Yes | — | — |
| IN | Inventory and associations | Yes | Yes | — |
| GE | Geometry | Yes | — | — |
| DM | Room dimensions and shape | — | Yes | Yes |
| FP | Footprint and utilization | — | Yes | Yes |
| EX | Exposure and placement | — | Yes | Yes |
| OP | Openings | Yes | Yes | Yes |
| CI | Circulation | — | Yes | Yes |
| RE | Spatial relationships | — | Potential | Yes |

Proposed category consolidation: SH and SI into DM; UT into FP; PL into EX. The matrix is illustrative, not a requirement to populate every category in every stage. Preserve traceability from old identifiers if renaming becomes necessary.

### Illustrative implementation organization

```text
evaluation/
  foundational/
    contract.py
    inventory.py
    geometry.py
    openings.py
  critical/
    inventory.py
    dimensions.py
    footprint.py
    exposure.py
    openings.py
    circulation.py
  functional/
    dimensions.py
    footprint.py
    exposure.py
    openings.py
    circulation.py
    relationships.py
```

Group related implementations by responsibility without requiring one file per rule. Shared geometry, navigation and other computational analysis should remain outside stage-specific implementations. The exact directory structure is not finalized.

## Documentation and enforcement

These conventions must be maintained as development rules, not merely informal recommendations.

- Maintain an authoritative evaluation specification describing stages, category vocabulary, naming, applicability, result semantics and architectural versus foundational boundaries.
- Maintain a canonical rule catalog or equivalent structured definitions with globally unique ID, descriptive name, category, stage, applicability and relevant policy parameters. Keep implementation, configuration, reporting and AI-facing descriptions aligned with it.
- Document how to introduce, modify, move, split or consolidate rules, including identifier traceability and applicability decisions.
- Validate rule definitions and configuration programmatically: recognized stages and categories, consistent ID prefixes, uniqueness, explicit applicability, valid referenced domain types and supported policy parameters.
- Enforce stage gating and result semantics in the evaluation orchestration; foundational failure must not produce an architectural score, and critical failure must not allow functional quality to compensate.
- Add focused automated checks for rule registration, configuration completeness, applicability behavior, stage execution and consistency of exposed metadata. Integrate appropriate checks into the development verification workflow so violations are detected rather than silently accepted.
- Keep foundational invariants protected from architectural configuration overrides. Distinguish missing configuration, missing required targets, not_applicable and inconclusive analysis.
- Provide concise contributor guidance referencing the authoritative specification; avoid duplicating the full rule catalog across guidance files.

The exact enforcement implementation, schema, tooling and migration approach will be selected after the remaining review. Prefer existing contracts and validation mechanisms over introducing unnecessary frameworks.

## Next steps

Review all functional evaluations, cross-reference coverage gaps and critical thresholds, finalize categories and rule responsibilities, and then prepare the implementation plan. Include the three critical responsibilities transferred from the original foundational group in progress note 2.

No evaluator code, runtime configuration or scoring behavior is changed by this planning note.
