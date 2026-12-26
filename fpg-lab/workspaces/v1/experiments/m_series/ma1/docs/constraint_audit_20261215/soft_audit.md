# MA1: complete soft-constraint and objective audit

## Scope and evidence

This review covers **all 11 registered soft-constraint keys** in
`src/fpg_core/floor_plan_solver/constraints/defaults.py`, their helpers, their
selection by the active MA1 profiles, and their use in refinement. It does not
optimize openings or change rules, weights, time budgets, coordinate precision,
room identities, optional-room choices, or refinement tolerances.

Source: feature-a commit `8ca1cbf3c6b677981b59ee9d41060836133bcee6`; solver
implementation is unchanged from `5a1890bdb8a90d78ca018c943446d693ea932246`.
The runtime-compiled saved snapshots are `inputs/103_snapshot.json` (13 room
candidates) and `inputs/108_snapshot.json` (15 candidates). They are more
representative of the reported workload than the checked-in five-second preset.
The initial and refinement profiles differ: comparisons must use one fixed
profile and, for refinement, the same starting floor plan.

Every implementation in `soft_candidates.py` is isolated and reversible. No
canonical solver file is changed. Raw benchmark results and final acceptance
decisions are maintained by the parent investigation; the table below measures
**model construction**, not CPU time attributable to a constraint. Shared caches
charge their first consumer, and CP-SAT later simplifies the whole model.

## Constraint-by-constraint ledger

Counts are additional variables / constraints from fresh **baseline initial**
models in `runs/dev_103_s19_w1_baseline/result.json` and
`runs/dev_108_s19_w1_baseline/result.json`.

| Registered soft key | Actual semantics and activity | 103; 108 construction | Performance assessment without changing meaning |
| --- | --- | --- | --- |
| `room_size_relations` | Worst applicable area-ratio excess for each configured cross-type or same-type rule. Upper bounds compare largest compared room with smallest reference; lower bounds reverse extrema. Excess is capped, normalized against a **fixed reference capacity**, and rounded upward. Multiple bounds use their worst penalty; rules use a weighted rounded average. Weight 1 in both stages. | 88 / 88; 92 / 92 | Type extrema are already cached. Constant-denominator ceiling inequalities can replace division exactly. Factoring the GCD of precision and scaled ratio is another exact opportunity, but was not added to the benchmark to avoid conflating hypotheses. Do not substitute actual reference area for its capacity: that changes scoring. Optional-room areas currently participate as zero when absent; changing that is a semantic change. |
| `room_relations` | Counts unsatisfied **soft** specification relations, with AND/OR target policy and source presence. In both snapshots the soft relation is kitchen–dining contact. Weight 1 in both stages. | 4 / 6; 4 / 6 | Small incremental cost because hard-rule adjacency helpers are reused. Preserve the existing one-way contact literal: true implies contact, but false does not prove separation. It is encouraged to be true by the objective. A pinned-geometry check must optimize these auxiliaries, rather than read an arbitrary feasible assignment. Exact reverse reification might increase cost and is not necessary for the equivalent rewrites tested here. |
| `floor_cluster_position` | Included rooms' bounding box is horizontally centered and/or moved toward the front, using configured component multipliers. Weight 1, **both internal multipliers zero** in the observed profiles. | 43 / 82; 49 / 94 | It still constructs presence and bounding-box helpers before returning zero. `cluster_zero` returns zero after the same settings validation and before constructing these helpers. These helpers define values for every legal base geometry and impose no extra layout restriction, so skipping them is safe. This is cleanup, not a promised material solve-time improvement. Nonzero configured preferences remain unchanged. |
| `room_center_line` | Mean normalized absolute distance of individual room centers from the floor center line, with absent rooms contributing zero. Distinct from cluster centering. | 0 / 0; 0 / 0 | **Disabled by outer weight zero**; builder already skips it. No active-workload optimization is obtained by modifying it. Its denominator counts configured rooms, not selected rooms; preserve that if enabled. |
| `dead_space` | Normalized empty area inside the present rooms' bounding rectangle: `ceil(10000 × (bbox_area − occupied_area) / max(1,bbox_area))`. Weight 1. | 64 / 116; 72 / 132 | Bounding-box membership guards are necessary for absent rooms. One product constructs bounding area and one variable-denominator division computes the score. `ceil_product` tests an exact product-and-linear-inequalities representation. Fixed-boundary area, absolute gap area, or fewer rooms in the box would change preference ordering. A coverage-derived upper bound on this penalty could be valid in a particular enabled profile, but requires preserving assumption-diagnostic behavior and was not silently imposed. |
| `hallway_efficiency` | Rounded mean of hallway-area ratio and unshared hallway-wall fraction. Wall fraction denominator is the total current hallway perimeter, not floor perimeter. It accounts for all configured hallway candidates and their zero geometry when absent. Weight 1. | 586 / 874; 682 / 1018 | Large duplicated geometry contribution; shared overlap/contact helpers are the separate geometry review's responsibility. The normalized perimeter ratio must remain exact; no replacement with absolute exposed length. `ceil_product` tests only its arithmetic representation. The positive-perimeter denominator is an existing restriction; a zero-weight shortcut must not inadvertently change it. |
| `bathroom_depth` | Mean normalized distance of bathroom/attached-bathroom centers from the back of the floor; minimizing it moves them away from the front. Weight **2 initial, 3 refinement**. | 4 / 6; 5 / 8 | Already a small linear expression, presence guard, and constant division. Exact ceiling-linearization is applicable; no reason to remove the preference or change it to origin-based depth. |
| `exterior_wall_exposure` | Equal-weight misses of configured soft exposure rules. Observed rules prefer kitchen back exposure and avoid its full front exposure. The actual saved rule tree is authoritative. Outer weight 10 in both stages. | 10 / 18; 10 / 18 | Small incremental count because expensive exact exposure geometry was already built by hard rules. Preserve exact full/partial/negative exposure semantics, rule-level averaging, and presence handling. Shared exposure optimization belongs to the geometry review; the soft wrapper is already modest. |
| `fully_shared_wall` | For each applicable room/rule, choose the best allowed wall group. Penalty is uncovered length beyond tolerance, with a positive penalty for zero-contact sides even when tolerance is generous, divided by the group's length. Round upward, then take the best group; finally average over present room/rule entries. Weight **2 initial, 4 refinement** in the saved snapshots (different from the checked-in profile). | **1,576 / 2,408; 2,058 / 3,138** | Main objective-formulation target. Original code repeats the same denominator across wall groups and rebuilds zero-contact literals. Two mathematically equivalent implementations are provided below: group identical denominators, then a stronger opposite-side maximum formulation. No wall group is forbidden and no score is relaxed. |
| `room_orientation` | Binary penalty if a selected room's longer side points against its preferred axis; squares satisfy either axis. The snapshots prefer veranda width along x. Weight 4 in both stages. | 1 / 3; 1 / 3 | Already tiny. Retain exact present/absent and square behavior. Turning preference into an orientation constraint would remove valid layouts and is rejected. |
| `seed_stability` | Rounded average movement and size deviation from prepared seed geometry, with integer ratios preserving configured component balance. Existing-plan seeds use origin displacement; center hints use doubled center displacement. | Absent initially | **Refinement only**; saved outer weight 0.1. Constant ceilings are eligible for exact linearization, but nested rounding must remain: flattening all fractions into one average changes the score. When position multiplier is zero, the code still constructs unused x/y absolute deviations; that is a small optional cleanup, not an initial-generation bottleneck. Hard seed tolerances are independent and must not be removed. |

The initial profile has ten listed keys, but center-line is skipped and cluster
position returns zero. `seed_stability` supplies the eleventh registry key and is
used in refinement. MA1's registry replaces hard rules, not these soft classes.

## Substantive exact reformulation: shared-wall scoring

### A. Combine equal denominators

For integer numerators and a common positive denominator,

`min_i ceil(n_i / d) = ceil(min_i(n_i) / d)`.

A room has wall lengths `(width, length, width, length)`:

- Four adjacent two-wall choices all have denominator `width + length`.
- Four three-wall choices have only two denominators: `2 × width + length`
  and `width + 2 × length`.
- Unrestricted two-wall groups additionally include `2 × width` and
  `2 × length`; those choices remain available.
- One-wall and four-wall policies remain supported, as do repeated applicable
  rules, optional hallways, tolerance flooring, and the no-contact penalty.

`shared_wall_grouped` computes every original excess, takes the minimum only
within equal-denominator groups, and divides once per distinct denominator.
It also shares exact zero-contact literals for the same room side.

In the two whole initial models this changes native integer-division counts:

| Case | Original | Grouped |
| --- | ---: | ---: |
| 103 | 78 | 41 |
| 108 | 87 | 44 |

Those are measured model counts, not a claim of proportional runtime savings.

### B. Choose the best contact on an interchangeable axis first

Within a group with a fixed number of sides of length `width` and `length`,
selecting the opposite side with greater shared contact never increases either
uncovered length **or** the zero-contact count. All independent choices exist
among the original allowed groups. Consequently:

- One selected horizontal wall uses `max(front_contact, back_contact)`.
- One selected vertical wall uses `max(left_contact, right_contact)`.
- Selecting both walls of an axis keeps both contacts.

`shared_wall_axis_best` applies this rule before computing excess, so only one
excess is built per distinct denominator. This preserves every minimum exactly,
including nonzero tolerance: both arguments of the original maximum move in the
same favorable direction as contact increases. It is a reformulation of an
internal scoring calculation, **not** a restriction requiring any particular
room wall to touch another room.

Its contact bounds rely on the mandatory base `NoOverlap2D` model: disjoint
positive contact segments cannot sum to more than their room side. That base
invariant is never disabled, including during assumption diagnostics. This
replacement is not intended to score arbitrary overlapping mock geometries.

### Degenerate-domain fallback found during adversarial review

Dropping an unchosen division also drops its result's upper bound. For present
rooms with both integer side lengths at least one, this is harmless: uncovered
length cannot exceed the group's total length; each missing side contributes at
least one unit of that length; nonnegative tolerance cannot increase excess.
Thus every old group's penalty is already at most `PENALTY_MAX`.

The public preparation code can technically round an extremely small positive
minimum (for example `1e-12` at scale 1) to zero. A present zero-width room can
violate that argument: with width 0, length 1, contacts `(0,0,0,1)`, and an
adjacent two-wall rule, an unchosen group's old penalty exceeds its bound even
though the best group does not. The original model is infeasible, whereas an
unguarded reduction would be feasible.

Both installed candidates therefore **fall back to the original scorer whenever
any prepared room has a minimum axis below one integer unit**. The reproduced
regression now remains infeasible under all three implementations. No existing
MA1 benchmark takes the fallback because its room minimums are positive integer
dimensions. This preserves the unusual existing public behavior instead of
silently correcting it as part of a performance experiment.

## Exact ceiling alternatives

The original helper introduces a dividend and a native integer division. For
positive integer `d`, result `q` in `0..maximum`, and the same declared bound on
`d`, it is equivalent to:

`n <= q × d <= n + d − 1`.

This remains equivalent at the original helper's legal negative-numerator edge
`n = 1 − d`, where `q = 0`; it does not silently broaden the dividend domain.

- `ceil_linear`: constant `d` needs two linear inequalities, eliminating the
  dividend variable and division.
- `ceil_product`: variable `d` uses one multiplication equality and the two
  linear inequalities. The hope is stronger propagation/relaxation; **that is a
  benchmark hypothesis, not a general fact that products are faster**.
- `ceil_both`: combines these alternatives, still with unchanged exact integer
  rounding and weights.

All current call sites satisfy `d >= 1` and their declared denominator bounds.
No epigraph-only approximation, reduced precision, linear proxy for a ratio, or
smaller penalty weight is used. Skipping an exact upper/lower inequality merely
because minimization may encourage it would require a separate proof and is not
what these candidates implement.

## Equivalence evidence and limits

`soft_equivalence.py` uses both independent integer arithmetic and the original
CP-SAT implementation as references. `soft_equivalence_results.json` records:

- 24,004 independent shared-wall arithmetic comparisons across dimensions,
  contacts, wall counts/arrangements, tolerances, and absence.
- 250 original/grouped/axis-best CP model comparisons, including rectangles in
  both orientations, squares, missing/full/partial contact, fractional tolerance
  flooring with coordinate factors 1 and 10, absent rooms, and duplicate rules.
- 63 original-versus-reformulated ceiling CP cases and 48,620 arithmetic
  equivalence checks, including legal negative numerators.
- An unfixed-variable disagreement search proved **INFEASIBLE** on its bounded
  numerator/denominator domain, plus 18 infeasible out-of-domain CP cases.
- The zero-minimum-axis regression is infeasible for original and both installed
  shared-wall variants, verifying the defensive fallback described above.

Run from the repository root with normal Core dependencies installed:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:fpg-lab python fpg-lab/src/fpg_lab/experiments/m_series/ma1/docs/constraint_audit_20261215/soft_equivalence.py
```

The research environment prepends `docs/_research_work/deps` to `PYTHONPATH`.
The checks are bounded evidence plus the algebraic arguments above, not an
exhaustive proof about every possible custom profile. Whole-model pinned-geometry
and benchmark results are part of the main investigation.

An equivalent model preserves legal layouts and their mathematical scoring.
It can still change the sequence of layouts found under a finite time limit.
Therefore first-feasible time alone is insufficient: use unchanged budgets,
time to a common penalty, per-component scoring checks, feasibility failures,
multiple seeds, and architecture/diversity checks before production promotion.
No claim is made that equality of the solver objective proves every downstream
architectural preference or identical sampled diversity.
