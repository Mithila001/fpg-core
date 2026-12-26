# Shared geometry and exposure constraint audit

Source: feature-a commit `8ca1cbf3c6b677981b59ee9d41060836133bcee6`
(solver implementation unchanged from `5a1890bdb8a90d78ca018c943446d693ea932246`).
Inputs examined: checked-in MA1 defaults and saved run snapshots 103/108.
This audit concerns initial/refinement floor-plan CP-SAT models, not openings.
All code changes in this folder are isolated research candidates. Production
source, profiles, constraint weights, units and time budgets are unchanged.

## Substantive finding: hard exposure need not enumerate every gap

The existing exact `exposure_literal` tries the room-wall start and every other
room's projected end as possible starts for an exposed segment. For each such
start it checks every potentially outward room. This is mathematically sound,
but builds a quadratic number of Boolean relations per tested room-wall. Across
many room-walls it can be cubic in the number of rooms.

A positive **hard** exposure requirement can instead introduce one integer
segment-start variable, contained in the wall, and exclude overlap with every
present outward blocker's projected interval. This uses a linear number of
relations per wall. This is a different mathematical formulation of exactly
the same existence requirement. It does not shorten the required segment,
change which side counts, ignore recessed blockers, or disable a rule.

The candidate deliberately retains the original exact exposure predicates for
all negative requirements and every soft score. An existential witness alone
must never be negated to infer that no exposed segment exists. A witness's
absence can mean only that the model did not choose a witness.

Implemented independent modes in `geometry_candidates.py`:

| Mode | Change | Acceptance condition |
| --- | --- | --- |
| `comparison_cache` | Canonical exact affine comparisons, including their complements, are shared within one model. | Same truth value for every integer assignment. |
| `exposure_witness` | Positive hard segment-existence rules use a variable segment start; hard full-wall requirements still use original exact predicates. | Same feasible geometric layouts; soft score still computed by original code. |
| `exposure_witness_all` | Also uses positive witness clauses for hard full-wall rules. | Same as above; negative and soft exposure remain exact. |
| `projection_cache` | Reuse pair-axis projected overlap and eligible exact contact results across consumers. | Same overlap/contact values, limits and optional absence semantics. |
| `projection_compact` | Replace four-auxiliary projection formula with a two-auxiliary affine-minimum formula. | Algebraically identical overlap for all endpoint positions. |
| `projection_compact_cached` | Combine the previous two independently measurable changes. | Both conditions above. |
| `cumulative_redundancy` | Add two cumulative capacity constraints already implied by contained non-overlapping rectangles. | No new geometric restrictions; only extra propagation. |

These modes have correctness evidence; a smaller model is not itself a speed
claim. The parent benchmark ledger contains the controlled runtime results.

## Equivalence arguments

### Segment witness

For a present room's wall interval `[s,e]`, a positive exposed segment of integer
length `m` exists exactly when an integer `t` satisfies `s <= t`, `t+m <= e`,
and, for every present outward blocker `[a,b]`, either `t+m <= a` or `t >= b`.
Those are the candidate's constraints. The original enumeration is complete:
if a valid segment exists, slide its start left until it reaches the wall start
or the end of a blocking interval. Both positions are among the original
candidates. Conversely each successful original candidate supplies a value of
`t` satisfying the witness formulation. The feasible projected room geometry
sets are therefore identical.

For a full wall, substitute `t=s` and `t+m=e`; no variable start is needed.
Outward direction uses the original exact inequalities: for example a front
blocker has `other.y_end <= room.y`, even when separated by an air gap. Equality
at projected endpoints is allowed, preserving the original positive-length
intersection convention.

Nested `all` requires every child with the same activation. Nested `any` selects
one or more valid children. An `all` room policy activates each present matched
room; an `at_least` policy requires at least the requested number of activated
present rooms. Each activated room has a valid requirement witness, so neither
policy admits an additional layout. Inactive optional rooms cannot qualify.
The top activation requirement uses `context.require`, preserving diagnostic
assumption guarding. Disabling an assumption permits all its activations to be
false, leaving no unintended hard policy requirement.

`minimum_or_full_wall` retains the original size split exactly, including
`length <= minimum` and the `minimum >= floor span` special case. Negative
`not_full_wall` and `no_exposure` retain their different original meanings.

### Comparison cache

Flatten the integer expression `left-right` into sorted `(variable index,
coefficient)` pairs and an integer offset. Equal expressions share the exact
same Boolean. For an integer expression `e`, `not(e <= 0)` is exactly
`-e + 1 <= 0`, so that complementary key shares its negated literal. Constant
expressions produce constant Booleans. The cache belongs to a single CpModel;
indices must never be shared across distinct models. The candidate does not
silently turn one-way ordinary adjacency into an exact predicate.

### Projected overlap and contact

For intervals `[a,b]` and `[c,d]`, signed overlap is
`min(b,d) - max(a,c) = min(b-a,b-c,d-a,d-c)`. The overlap remains
`max(0,signed_overlap)`. Thus four auxiliaries/constraints (maximum start,
minimum end, signed difference, nonnegative clamp) can become two (minimum of
four affine expressions, nonnegative clamp). Negative gaps, containment,
touching endpoints, and zero-length intervals have the same answers.

Projection reuse keys include both endpoint variable pairs and the declared
limit, canonicalizing pair order. Contact reuse includes the two face variable
indices, projection variable index and limit. Exact face equality remains
bidirectional. Optional hallways already have zero dimensions and coordinates
when absent, so their projected and contact lengths remain zero. Nothing is
guarded by a particular hard-rule assumption: these are shared geometric
definitions, not policy requirements.

### Redundant cumulative capacity

At any x-coordinate, rectangles whose x-intervals cover that coordinate have
disjoint y-intervals inside `[0,floor.length]`. Their lengths therefore sum to at
most `floor.length`. This is exactly `AddCumulative(x_intervals, lengths,
floor.length)`. Exchanging x/y gives the second capacity. Existing optional
intervals are reused so absent rooms consume no capacity. The candidate leaves
`AddNoOverlap2D` and all existing containment constraints in place; cumulative
constraints alone would not replace two-dimensional non-overlap.

## Complete shared-helper review

| Source/helper | Current semantics and cost | Decision / equivalent opportunity |
| --- | --- | --- |
| `model.py: _create_room_variables` | Per-room presence, x/y, sizes, endpoints, area, optional intervals. Endpoints equal origin plus size; area is exact multiplication. | Keep geometry, optional intervals and identity contracts. Bound tightening belongs to the hard-constraint audit. A variable rectangle's area cannot be replaced by a constant target area. |
| `model.py: create_model_context` | Containment by variable domains, optional hallway count, global `NoOverlap2D`. | Retain the global constraint. Test redundant cumulative capacity as additional propagation, not relaxation. |
| `model.py: apply_seed_policy` | Optional hints and separate hard positional/size tolerances. | No hint removal, snap-grid change or tolerance reduction. The no-hint initial model and existing-plan refinement semantics must stay distinct. |
| `model.py: ModelContext.require` | Policy assumptions guarded separately from unconditional shared definitions. | Preserve in every candidate. Caching must not move a policy requirement into an unconditional shared definition. |
| `geometry.py: frontmost_wall_y` | Minimum present front edge; absent rooms contribute floor length. One candidate auxiliary per room. | Mandatory-room candidates can theoretically collapse to direct y variables, but presolve already fixes presence. Low priority compared with partial exposure and objective products. |
| `geometry.py: adjacency_literal` | Cached by ordered room IDs and required overlap. One-way contact implication with four side witnesses. | Keep this polarity. Reusing the exact attached-bathroom predicate here without reviewing every consumer could strengthen the model; ordinary false adjacency does not mean no geometric contact. |
| `geometry.py: exact_or_literal` | Exact OR of supplied literals, including the empty case. | Compact native Boolean encoding already. Singleton/constant simplification saves small construction cost but is usually removed by presolve; not promoted as a runtime result. |
| `geometry.py: violation_when_present` | Present room's violation equals not-satisfied; absent violation is zero. | Keep exact activation semantics; cannot simply use `1-satisfied` for absent rooms. |
| `geometry.py: active_linear_penalty` | Exact expression when present, zero otherwise. | Keep bounded reification; a raw expression may incorrectly penalize absent rooms. |
| `geometry.py: priority_selection_literals` | First present candidate in supplied order, quadratic prefix comparisons. | An exact prefix-present chain could be linear. Current room-center preference is disabled in these saved/default profiles; no material initial-model gain expected here. Do not reorder candidates or collapse identities. |
| `exposure.py: _and / _or` | Exact Boolean connectives, used by both positive and negative rules. | Keep exact global helpers. Positive hard witness specialization is separate; replacing these helpers globally with one-way clauses is incorrect. |
| `exposure.py: _le` | Exact integer comparison; no affine-expression reuse. | `comparison_cache` tests duplicate/complement reuse separately. |
| `exposure.py: exposure_literal` | Exact full-wall / continuous-gap visibility, all present outward rooms block even across gaps. Cache by room, side, minimum. Partial search is quadratic per wall. | Main formulation candidate: hard positive witnesses. Keep exact predicate for negative policies and scoring. |
| `exposure_rules.py: apply_rules` | Recursive all/any expressions, present-room all or at-least counts, full/not-full/any/no-exposure/minimum/minimum-or-full cases. | Specialized hard compiler preserves all cases; original soft compiler remains unchanged. |
| `h_fully_shared_wall.py: _shared_wall_groups` | Pairwise projected overlaps and exact wall contacts, reused between the pair's opposite sides within this feature. Shared sides are sums of disjoint contact segments. | Cross-feature cache is safe for exact geometry; non-overlap is needed for sum-of-contact semantics. Do not replace total shared coverage with a single neighbor's overlap. |
| `h_fully_shared_wall.py: _projected_overlap` | Four auxiliaries per axis; exact min/max/clamp. | Compact affine minimum and independent reuse candidates. |
| `h_fully_shared_wall.py: _touching_overlap` | Contact equals projection exactly when faces coincide, otherwise zero. | Exact contact reuse with identical bound. Keep reverse equality; a one-way touch Boolean could hide unwanted contacts. |
| `h_bathroom_hallway_shared_wall.py: _shared_side_overlaps` | Recomputes same projected overlap for opposite sides, then exact contact. | Reuse common projected overlaps and matching contacts. Keeps every side and full allowance math unchanged. |
| `h_hallway_shared_wall.py: _interval_overlap` | Same projected-overlap formula, separately rebuilt by other consumers. | Shared cache/compact helper. |
| `h_hallway_shared_wall.py: _limit_overlap_if_equal` | Exact face equality activates a maximum-length policy. | Do not turn equality into an optional positive witness: that would allow contact to evade its cap. Geometry cache can serve it while requirement remains assumption-guarded. |
| `h_hallway_parallel_overlap.py` | Uses projected overlaps even for offset corridors; orientation rules are not the same as width-axis specification. | Projection cache composes with the hard-review orientation candidate. Preserve offset-pair behavior. |
| `s_hallway_efficiency.py` | Rebuilds overlap/contact geometry for all hallway/other pairs; exact exposed perimeter and variable-denominator penalty. | Its imported overlap function participates in the cache. Inline contact reuse is a further small candidate; this prototype does not rewrite the objective. Denominator work belongs to soft audit. |
| `h_attached_bathroom_pairing.py` | Exact side contacts make unwanted extra bedroom connections count, enforcing one-to-one physical pairing. | The hard audit has a separate exact equality/axis-overlap reuse candidate. Never substitute ordinary one-way adjacency. |
| MA1 `constraints.py` | Local hallway/room-relation/aspect replacements; veranda side exposure calls exact helper directly. | Hard rule compiler does not alter this local exact exposure call. Kitchen/dining route math is audited separately by the hard reviewer. |

## Verification

`geometry_test.py` compares the original hard exposure compiler, partial-witness
compiler and full-positive-witness compiler against independent integer-grid
geometry in 776 cases (2,328 CP solves). Cases cover gaps between blockers,
outward separated blockers, touching endpoints, all four wall directions,
zero/absent rooms, negative exposure policies, nested expressions, at-least
selection and diagnostic disablement. All passed.

Five free-variable contradictory models prove exact affine-comparison cache
results cannot differ from their arithmetic predicates within the tested
domains. Four free-variable contradictory models prove projected-overlap
equivalence over every interval with endpoints in `[0,6]`, including zero
lengths. Three contradictory models compare every bathroom/hallway side's
contact under the three projection modes over free two-dimensional endpoints;
all were infeasible, so no counterexample exists in that finite domain.

The cumulative implication additionally has exhaustive independent geometric
checks over all non-overlapping pairs of positive integer rectangles in a 3×3
floor. Exact counts and results are in `geometry_test_results.json`.

These tests substantiate formulations, not a broad statistical speedup or
distributional diversity guarantee. Equivalent layout sets preserve room for
diversity, but a different encoding can change which valid layouts a timed
stochastic search reaches. Runtime comparisons must therefore retain the same
inputs, seeds, worker count, budgets and score definition, including failures.

## Prototype and integration limits

The isolated candidate installer monkey-patches private functions only within
the benchmark process. This is deliberate research scaffolding and must not
become production stage dispatch. A promoted implementation should put caches
and typed helper methods inside the actual model context, and give the hard
exposure compiler a direct entry point. Public inputs, result types and rule
definitions do not need to change. Every mode returns a restore function so
control models use the original implementations.

Caches are model-local and keyed by actual variable indices, not room names or
values from a previous run. The projection prototype accepts the IntVar
endpoints used by current active callers; widening it to arbitrary affine
expressions requires canonicalization, as implemented for comparison caching.
Benchmarks must use independently built control and candidate models.
