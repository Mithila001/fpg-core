# Complete shared-contact reuse candidate

`contact_candidates.py` is a separate experiment building on the frozen
`geometry_candidates.py` mode `projection_compact_cached`. It does not modify
that earlier candidate or production source.

API: `restore = contact_candidates.install("shared_contacts")`. Build the model,
then call `restore()` in a finally block. The installer first installs the
existing compact projection/contact cache and then replaces only
`HallwayEfficiencyConstraint.build_penalty`. A production implementation should
call typed model-context helpers directly rather than import this installer.

## Exact change

The original hallway-efficiency scorer calculates pair-axis overlaps and then
creates four separate exact face-equality Booleans and contact-amount variables
for each hallway/other-room pair. It repeats them when the same pair is visited
in reverse order and when fully-shared-wall scoring later needs the same
geometric contacts.

The replacement obtains each amount from the already-reviewed
`h_fully_shared_wall._touching_overlap` helper. Under the installed cache, face
order is canonicalized and the projection variable is shared, so exact contact
amounts can be reused across consumers and both directions of a hallway pair.

The defining function remains:

`contact = projected_overlap if first_face == second_face else 0`.

Face equality stays exactly reified. An absent optional room has zero geometry,
giving zero projected overlap and zero contact. No presence rule, penalty weight,
side selection, normalization, rounding, room identity, count, search budget or
precision changes.

The new function preserves the original area term, perimeter sums, exposed-wall
equations, exposed-wall variable bounds, positive total-perimeter domain,
variable-denominator ceiling and weighted average. It preserves the original
infeasibility when hallway candidates exist but all are absent and total
perimeter is zero; it does not silently clamp that denominator or fix that
separate behavior.

### Contact upper bound

The old duplicate contact variable declares an upper bound of
`max(floor.width, floor.length)`. The shared helper declares the contact's axis
span. This does not narrow its feasible values: the contact is already either
zero or a projected overlap bounded by that exact axis span. Reusing the
existing helper therefore preserves the domain implied by the original
constraints while enabling the same cache key across consumers.

## Verification

`contact_test.py` passed:

- **408 fixed-geometry scoring cases**, using independent integer arithmetic
  for expected values and independently constructed original/candidate models:
  **816 solves**. Cases include separated rooms, positive contact, endpoint
  contact, two hallways, optional absence, all hallways absent, no hallway,
  unequal floor dimensions, and area multipliers zero, one and three.
- **Three free-geometry mismatch models**, with variable coordinates and an
  optional hallway, original non-overlap, and area multipliers zero/one/three.
  Every model asked whether the original and candidate full hallway penalty
  could differ. All three were **INFEASIBLE**.
- A native reuse check constructs hallway-efficiency geometry followed by
  fully-shared-wall geometry for the same pair. The contact cache remains at
  four entries, confirming actual reuse of the four exact directional amounts.

Tests ran on CPU 2, outside the root performance benchmark's CPUs 0 and 1.
No performance benchmark was run by this reviewer. Compare this mode against
`projection_compact_cached`, not only the original baseline, to measure the
incremental benefit of contact reuse.
