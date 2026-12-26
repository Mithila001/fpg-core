# Independent adversarial review of geometry candidates

Reviewer: soft-objective audit agent, independently reviewing
`geometry_candidates.py` against the canonical exposure, overlap, model, and
infeasibility-diagnostic implementations. **No blocking feasible-set mismatch was
found for these geometry variants in their intended runtime domain.** This is a
semantic review, not a performance endorsement or production promotion.

## Positive hard exposure witnesses

The original exact predicate enumerates candidate segment starts at the room's
edge and projected blocker endpoints. The witness implementation permits an
arbitrary integer segment start inside the room edge and, for every outward
present blocker, requires the whole segment on one side of its projection.

These describe the same existence condition. If a clear segment exists, its
containing free interval begins at the room edge or a blocker end; shifting the
segment to that endpoint supplies an original candidate. Conversely, every
original successful candidate is a valid witness. Outward blockers do not need
to touch the room: the candidate uses the same outward inequality as the
original. Equality at an endpoint remains allowed; absent blockers are ignored.

Full-wall witnesses use the whole original wall interval, with the same
left-of/right-of-blocker alternatives. The special minimum-or-full-wall policy
retains the original `length <= minimum` branch and the `minimum >= floor span`
behavior. The mode that changes only partial exposure leaves full exposure
exact. The mode that changes all positive hard leaves still preserves exact
predicates for **negative** exposure leaves and every soft score.

The enabled/witness literal is intentionally one-way. That is sufficient for
hard requirements and does not incorrectly treat an unselected witness as
evidence that exposure is false:

- For `all`, every present target's requirement is enabled.
- For `at_least k`, at least k sufficient witnesses must be selected; a witness
  implies target presence, so absence cannot satisfy the count.
- An `all` node requires every child; an `any` node selects at least one child.
- Negative leaves use the original exact predicate, negated only when the
  requirement is selected.

No witness is placed into the exact exposure cache. Other consumers continue
to obtain the original exact literal rather than accidentally receiving a
possibly unselected witness.

### Diagnostic assumptions and validation

The external `enabled == 1` / count requirement is guarded through
`context.require`, preserving the assumption mechanism. When an assumption is
disabled, setting all its enabled/choice literals false leaves its auxiliaries
satisfiable for any legal base geometry. Geometry definitions are still
unconditional, as in the original implementation.

Public `HardConstraintUse` validation remains unchanged and rejects invalid
side/coverage trees, empty Boolean nodes, invalid count policies, and nonpositive
or nonfinite explicit minimum lengths before either private implementation is
called. The special floor-span error is retained. Private helpers are not a new
public API for malformed dictionaries.

## Affine comparison cache

The cache keys the flattened integer expression `left - right`, including
variable indices, coefficients, and offset. Its complement key is correct:
`not(E <= 0)` is `-E + 1 <= 0` for integer E. Identical and complementary
predicates share a Boolean; no approximation or one-way weakening is introduced.

The cache is attached to the model, not global across models. Exact definitions
are not assumption-guarded, matching the original helper. Constant comparisons
return fixed Boolean-domain integer constants, compatible with `.Not()`.
General coefficients and offsets were checked, not just unit-coefficient
coordinate comparisons. It may miss equivalent expressions that differ by a
common factor; that affects reuse, not correctness.

## Projection/contact caches and compact overlap

The projection key includes both start/end pairs, symmetrizes only the room-pair
order, and includes the axis bound. Current callers supply ordinary model
IntVars. It does not attempt to use a bare variable index as the identity of an
arbitrary affine expression.

The compact identity is exact:

`min(end_a,end_b) - max(start_a,start_b)`

`= min(end_a-start_a, end_a-start_b, end_b-start_a, end_b-start_b)`.

Taking the maximum with zero preserves touching/disjoint/overlapping
projections. The existing containment domains justify the same signed-span
bounds. Zero geometry for absent optional rooms contributes zero projection.

Contact cache keys include the unordered equality-face pair, projection
variable, and length bound. Equality is symmetric and projection is exact, so
this sharing is safe. The bathroom helper replacement retains all four
directions and the same axis-specific limits; hard-policy caps stay guarded in
their callers. These definitions cannot leave a hidden hard rule enabled after
its diagnostic assumption is removed.

## Redundant cumulative capacities

At any x-coordinate, rooms whose x-intervals overlap must have disjoint
y-intervals under the mandatory `NoOverlap2D` constraint. All are contained in
the floor, so their lengths sum to at most the floor length. The analogous
statement holds on y. The two added cumulative constraints state precisely
those consequences, using the original optional intervals and nonnegative
opposite-axis demands. They do not fix room order or orientation, require
presence, or remove a legal packed layout. Zero-length intervals/demands do not
create an additional restriction. This reasoning relies on mandatory base
non-overlap and containment, which diagnostic assumptions do not disable.

Whether additional cumulative propagation speeds up this model is empirical;
the solver may already derive similar information internally.

## Additional adversarial evidence

`crossreview_geometry_test.py` supplements the original candidate tests with:

- 600 logical cases / 1,800 original-and-candidate solves covering two target
  rooms, count thresholds 1/2/3, no matching target rooms, nested positive and
  negative nodes, optional absence, zero-width projected blockers, minimum
  equal to the wall/floor span, and disabled/enabled diagnostic assumptions.
- Four unfixed-variable affine-counterexample models with non-unit and negative
  coefficients; every attempted disagreement was infeasible.
- Five public-invalid-minimum validation cases: zero, negative, Boolean, NaN,
  and infinity, all still rejected.

All passed; results are in `crossreview_geometry_test_results.json`. The
original `geometry_test.py` separately covers projection/contact counterexamples
and redundant capacity geometry. No candidate body was edited by this review.
Whole-model equivalence checks and repeated performance results remain required
before accepting an optimization.
