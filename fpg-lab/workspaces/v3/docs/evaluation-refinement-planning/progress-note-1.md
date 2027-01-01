# Evaluation refinement — Progress note 1

## Proposed three-stage evaluation architecture

The evaluator should distinguish foundational validity, critical architectural acceptability, and functional quality. These are sequential stages with different responsibilities, rather than equally weighted categories in a single score.

### 1. Foundational validation

**Question:** Is the candidate valid data for architectural evaluation?

- Validate the candidate contract, references, inventory and foundational geometric integrity.
- Do not assign a numerical score to foundational validation.
- If validation fails, reject the candidate, return diagnostic findings and skip both architectural evaluation stages.

### 2. Critical score

**Question:** Does the floor plan satisfy essential architectural requirements?

- Evaluate critical architectural requirements only after foundational validation succeeds.
- Produce a critical score reflecting satisfaction of those requirements.
- If any applicable critical requirement fails, restrict the final score to a configurable ceiling and skip functional evaluation.
- The ceiling may be configured, for example, to 40, 50 or 70 on a 100-point scale.
- All applicable critical requirements must pass before the candidate can proceed to functional evaluation.

### 3. Functional score

**Question:** How good is the architecturally acceptable floor plan?

- Evaluate quality, efficiency, convenience and spatial relationships.
- Run only after critical requirements pass.
- Allow the candidate to achieve the higher scoring range based on functional quality.

## Evaluation lifecycle

```mermaid
flowchart TD
    A[Candidate] --> B[Foundational validation]
    B -->|Fail| C[Invalid candidate: no score]
    B -->|Pass| D[Critical evaluation]
    D -->|Any critical failure| E[Critical score within configured ceiling]
    D -->|All applicable critical rules pass| F[Functional evaluation]
    F --> G[Final evaluation score]
```

For example, with a critical ceiling of 50, candidates failing critical evaluation cannot score above 50. Candidates passing critical evaluation become eligible for the higher scoring range up to 100. The exact score mapping is not yet specified.

## Governing principle

Architectural quality must not compensate for architectural unacceptability. Neither architectural acceptability nor functional quality can compensate for invalid foundational data.

The distinction between stages is independent of the underlying geometric analysis: shared analysis capabilities may support multiple stages without duplicating their implementation.

## Existing evaluator inventory

The initial proposed classification of the existing 57 rules is recorded in [existing-evaluation-info.md](existing-evaluation-info.md):

| Stage | Rules |
|---|---:|
| Foundational validation | 9 |
| Critical evaluation | 21 |
| Functional evaluation | 27 |

This classification is a planning baseline, not a finalized assignment or an implemented runtime change.

## Open decisions

- Critical score calculation, including how individual critical failures affect the score below the ceiling.
- Functional score calculation and its mapping into the final score above the critical ceiling.
- Handling of undetermined, blocked, error and not-applicable results at each stage.
- Final rule classification, including rules that combine foundational and architectural concerns.

No evaluator implementation, configuration or scoring behavior is changed by this note.
