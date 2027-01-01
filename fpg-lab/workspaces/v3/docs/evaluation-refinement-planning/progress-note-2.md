# Evaluation refinement — Progress note 2

## Foundational validation: agreed design direction

Building on [progress-note-1.md](progress-note-1.md), foundational validation protects system and domain integrity rather than enforcing architectural business rules. It is a prerequisite for meaningful architectural evaluation, not a scored evaluation category.

The distinction is not whether a requirement is mandatory: critical architectural requirements are also mandatory. The distinction is what the requirement protects.

## What belongs in foundational validation

- **System integrity:** data contracts, identity, reference consistency and computational correctness.
- **Universal applicability:** invariants that hold for every candidate supported by the current domain model.
- **Policy independence:** rules whose meaning does not change with architectural preferences or requirements.
- **Evaluation prerequisites:** conditions necessary for reliable and meaningful downstream analysis.
- **Problem identity:** consistency with the trusted requested inventory and explicitly specified associations, so the evaluator assesses the intended problem rather than a different one.

Foundational rules should generally be fixed system-level invariants. Limited technical configuration, such as numerical tolerances, is appropriate. Failure rejects the candidate without an architectural score.

## What does not belong in foundational validation

- Architectural acceptability requirements, even when mandatory.
- Room dimensions, placement, accessibility, privacy, and other architectural policies.
- Spatial restrictions imposed by a particular site or building requirement rather than the integrity of the geometric representation.
- Architectural ownership limits or other policy-driven restrictions on otherwise valid associations.
- Functional quality, efficiency, convenience and preferences.
- Duplicate checks that do not establish an independent invariant.

Architectural requirements belong in critical evaluation when essential, or functional evaluation when measuring quality. They should not be promoted to foundational validation merely because they are important.

## Classification test

Does violating the rule invalidate the candidate as a supported representation of the requested problem, undermine system integrity, or prevent reliable evaluation? If so, it belongs in foundational validation.

If the candidate remains a valid and evaluable representation but violates an architectural requirement, the rule belongs in critical evaluation.

| Foundational validation | Critical evaluation |
|---|---|
| System and domain invariants | Architectural business rules |
| Candidate integrity | Architectural acceptability |
| Generally fixed | Driven by architectural policy and requirements |
| Failure means no architectural score | Failure means restricted score and no functional evaluation |

## Agreed restructuring of the nine existing rules

The original rule identifiers refer to [existing-evaluation-info.md](existing-evaluation-info.md). These decisions are accepted for refinement planning; implementation is deferred until the broader evaluator review is complete.

| ID | Existing rule | Decision | Rationale |
|---|---|---|---|
| CT-01 | Candidate contract | Keep | Enforces the system data contract. |
| IN-01 | Room inventory compliance | Keep | Ensures the candidate represents the trusted requested problem. |
| IN-02 | Reference integrity | Keep and extend | Protects identity references and association consistency. |
| IN-03 | Ensuite ownership integrity | Split | Combines structural association integrity with an architectural ownership limit. |
| GE-01 | Room polygon validity | Keep | Ensures room geometry is supported by downstream computational operations. |
| GE-02 | Buildable boundary containment | Move to critical | A polygon outside the buildable boundary can remain valid geometry; the violation concerns a trusted spatial requirement. |
| GE-03 | Room overlap prevention | Keep and consolidate | Conflicting interior occupancy undermines wall ownership, circulation and area analysis. |
| GE-04 | Footprint connectivity | Move to critical | Disconnected geometry can be valid and evaluable; a single connected footprint is an architectural requirement of the current scope. |
| GE-05 | Unambiguous wall ownership | Consolidate with GE-03 | The existing check detects shared boundaries combined with overlapping interiors, substantially duplicating overlap prevention. |

### IN-03 split

| Existing check | Destination |
|---|---|
| Attached bathroom must reference an existing bedroom owner | Foundational: reference and association integrity |
| Explicitly requested ownership association must be preserved | Foundational: reference and association integrity |
| A bedroom may own at most one attached bathroom | Critical: architectural ownership limit |

An invalid reference or incompatible owner type violates the supported association model. Multiple ensuites can be represented consistently but violate the current architectural policy. Preserve distinct diagnostic findings when consolidating structural checks.

### GE-03 and GE-05 consolidation

Retain a single spatial occupancy integrity responsibility. Shared room boundaries are allowed; conflicting interior occupancy is not. GE-05 currently checks a subset of overlapping-room cases with shared boundary segments, rather than a comprehensive independent wall ownership invariant. Consolidation should preserve useful diagnostics and review the existing numerical tolerance differences rather than silently weakening overlap detection.

## Resulting foundational responsibilities

1. Candidate contract validity (CT-01).
2. Room inventory consistency (IN-01).
3. Reference and association integrity (IN-02 plus structural checks from IN-03).
4. Room polygon validity (GE-01).
5. Spatial occupancy integrity (GE-03 consolidated with GE-05).

Transfer the architectural portion of IN-03, GE-02 and GE-04 to critical evaluation.

These are five planned responsibilities, not necessarily five final implementation functions or rule identifiers. Preserve traceability to the existing rules during later implementation.

## Next refinement work

Apply the same classification test to the remaining critical and functional rules. Identify mixed responsibilities, duplicates and misplaced foundational checks before finalizing the complete evaluation architecture.

No evaluator code, configuration, rule identifiers or runtime scoring behavior is changed by this planning note.
