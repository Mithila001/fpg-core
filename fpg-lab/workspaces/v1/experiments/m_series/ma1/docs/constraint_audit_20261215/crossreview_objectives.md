# Independent adversarial review of objective and route candidates

Reviewed by the shared-geometry reviewer independently of the candidate author.
Scope: `soft_candidates.py` grouped shared-wall scoring, axis-best shared-wall
scoring, constant/variable ceiling reformulations, and `hard_candidates.py`
integer-disk route hull. Candidate bodies were not edited during this review.

**Finding:** no geometric or scoring mismatch was found for the active MA1
model contracts. A degenerate zero-dimension edge outside those active profiles
was found jointly with the soft reviewer and is now protected by an original-
implementation fallback in the installed candidate. The reductions are algebraic reformulations, not weight
changes, smaller tolerances, removed room choices or weakened constraints.
Runtime superiority remains a separate empirical question.

## Shared-wall grouping

The original enumerates allowed wall groups, computes each group's excess and
positive total wall length, rounds its ratio upward, and then takes the minimum.
For every fixed room geometry and positive denominator `d`, ceiling is monotone:

`min_i ceil(N_i / d) = ceil(min_i N_i / d)`.

The grouping candidate combines only groups having identical width/length
coefficients, so their denominators are the same expression for every geometry.
Different denominator classes remain separate options. This avoids the invalid
shortcut of moving a minimum across different ratios.

### Hidden bound check

It is not enough to show that minimum scores match. The original constrains
every group's penalty variable to `0..PENALTY_MAX`, including groups that are
not chosen. Eliminating an unused group could otherwise relax feasibility.

For a present room whose prepared minimum dimensions are at least one, each side length is at least one integer step and
contacts are nonnegative. For a group of total length `L`:

- uncovered-length excess after a nonnegative allowance is at most `L`;
- the number of zero-contact sides is at most the number of sides, hence at most `L`;
- zero is at most `L`.

Therefore original excess is between zero and `L`, and its normalized penalty
already fits `PENALTY_MAX`. No hidden feasibility restriction is removed. For an
absent optional room, sizes, contacts and missing-side indicators are all zero;
the denominator is clamped to one, so its penalty is exactly zero in both models.

### Degenerate-dimension edge found and guarded

The generic preparation code uses `ceil(value*scale - 1e-9)`. An extremely tiny
positive public width can therefore prepare as zero; the positive-dimension
premise above is not universally guaranteed by input validation.

For a present room of width zero and length one with side contacts
`(0,0,0,1)`, a two-adjacent-side rule has an unchosen group with two absent
contacts but total length one. Its original normalized penalty would exceed
`PENALTY_MAX`, making the original model infeasible. The unguarded grouped and
axis-best formulas select a different group and would admit this geometry.
This is a real semantic difference even if the original restriction is an
unintended artifact. An optimization must not silently fix or remove it.

The final **installed** grouped and axis-best candidates inspect the original
prepared rooms and fall back to the original shared-wall scorer if any minimum
width or length is below one. This preserves the original behavior on every
such input, including optional-room combinations, without changing active MA1
models. The raw mathematical helper functions remain unguarded research internals
and must not be used directly as replacements. An independent native regression
confirmed original/installed-grouped/installed-axis are all infeasible for the
counterexample, while both raw unguarded formulas are feasible. The positive-
dimension fast path is unchanged.

## Axis-best shared-wall scoring

For one selected horizontal side, front/back share the same width. Selecting
the larger contact reduces uncovered length and never increases the
zero-contact indicator. The same argument holds for the two vertical sides.
Consequently maximizing contact on a singly selected axis minimizes both
arguments of the original maximum simultaneously. There is no tradeoff between
the two penalty components.

All currently valid group forms preserve the required independent choices:

| Requested group | Options retained |
| --- | --- |
| One side | Best horizontal side or best vertical side. |
| Two adjacent sides | One horizontal plus one vertical; every such pair is adjacent. |
| Any two sides | Both horizontal, both vertical, or one of each. |
| Three sides | Both horizontal plus the best vertical, or both vertical plus the best horizontal. |
| All four sides | Both sides of both axes. |

For fixed axis counts, denominator and allowance are unchanged. The exact
minimum excess is computed before the same rounded ratio. The final minimum
across different denominator classes and the outer average remain unchanged.

### Optional rooms, duplicate rules and conditions

The candidate continues to call the original `_shared_wall_groups`, preserving
room-type filtering and each rule's `when` condition. It preserves each yielded
rule as a separate penalty and active-count entry, including duplicate or
simultaneously applicable rules. Sharing a missing-side indicator does not
deduplicate a rule's contribution.

The cache key `(room identity, side)` is safe here because the original helper
computes one side-contact tuple per room and yields that same tuple for every
applicable rule. This would require reconsideration if future rule-specific
contact definitions were introduced.

The maximum-contact auxiliary is bounded by floor span. That bound is valid
because the mandatory `NoOverlap2D` invariant makes positive neighbor contact
segments on a given room wall disjoint. Contact totals cannot exceed that
room's side length. Removing structural non-overlap would invalidate this and
several original scoring assumptions; that is outside this optimization.

## Ceiling reformulations

For a positive integer denominator `d`, integer result `q` satisfies
`q = ceil(n/d)` exactly when:

`n <= d*q <= n+d-1`.

The constant-denominator candidate expresses these two linear bounds. The
variable-denominator candidate creates the exact product `p=q*d` and applies
the same bounds. This preserves all integer rounding boundaries, including
zero, exact multiples, the step just above a multiple, and the legal negative
numerator boundary `n=1-d` where `q=0`.

The old dividend bound is also preserved implicitly. With `0 <= q <= M` and
`1 <= d <= D`, the new bounds imply `0 <= n+d-1 <= (M+1)*D-1`. Conversely the
original nonnegative dividend and division equality imply the two new bounds.
The new product bound `M*D` cannot exclude a valid original result.

Every active variable-denominator caller reviewed uses a positive denominator
with a genuine upper bound: shared-wall group length, shared-wall active count,
hallway perimeter, or clamped bounding-box area. Current constant-denominator
calls have positive constants and do not pass an inconsistent upper bound.

**Scope caveat:** the private prototype is not a generic signed-division
replacement. A negative denominator or an incorrect `denominator_max` could
break equivalence. In particular, the constant rewrite ignores a hypothetically
supplied `denominator_max < denominator`; the old helper would impose an extra
dividend restriction in that invalid-bound case. No reviewed active caller has
that condition. A production implementation should make these preconditions
explicit or preserve a fallback for unsupported inputs.

## Route hull

The route candidate retains the same adjacency witnesses, integer connection
points, endpoint bounds and activation literal. It replaces only
`dx²+dy² <= radius²` with facets of the exact convex hull of integer points in
that disk. It is not a coarse polygonal approximation.

For every integer x between `-radius` and `radius`, the generated extreme y
values are `±isqrt(radius²-x²)`. Every feasible lattice point on that vertical
line lies between those extremes, hence lies inside their convex hull. Every
generated extreme is inside the Euclidean disk, and the disk is convex, so the
hull lies inside the disk. Therefore the hull's integer points are exactly the
original allowed integer deltas. The facet orientation and integer normalization
were independently checked against lattice points inside and outside the disk.

When the route witness is false, the original unguarded delta/square auxiliaries
do not restrict point positions: their declared bounds cover every difference
of the bounded points. Their removal therefore does not introduce another
layout. When the witness is true, all endpoint and disk requirements match.
Coordinate scaling and radius rounding are unchanged. Radius zero is handled
as the singleton origin, and large radii retain the original implementation.

## Independent checks

`crossreview_objectives_test.py` and its JSON results record:

- **58,320** exhaustive shared-wall arithmetic cases. These use every integer
  contact from zero through the relevant side length, not only representative
  zero/half/full contacts. They cover every allowed group shape and allowances
  of zero, intermediate size and larger than total perimeter.
- **Five free-contact CP-SAT mismatch models**, all **INFEASIBLE**. Contacts can
  vary independently within each side's length, and room presence is a decision
  variable. Each model includes two simultaneously applicable, different rules
  for the same room. The solver was asked to find any difference between the
  original score and either replacement; no difference exists in those domains.
- **25,984 integer-delta checks** over radii 0, 1, 2, 3, 7, 13, 40 and 63,
  including points outside each disk's bounding square. Original squared
  distance and all candidate hull facets agree in every case.
- **Five degenerate-domain regression models** demonstrate the unguarded
  difference and confirm both installed candidates preserve the original result
  through their fallback.

The author's separate ceiling tests were read alongside the algebraic proof;
they were not merely treated as a pass label. No original/candidate implementation
file was changed by this cross-review. These checks were run on CPU 2, outside
the root benchmark's CPUs 0 and 1.

## Recommendation boundary

The guarded grouped, guarded axis-best and valid-positive-denominator ceiling changes are safe
to compare at unchanged budgets and weights. The route hull is also exact on
the original integer grid. These findings justify a controlled performance
recommendation if the benchmark shows a repeatable gain. They do not alone
prove faster wall-clock generation, equal finite-budget architectural output,
or unchanged sampling frequencies across different layouts.
