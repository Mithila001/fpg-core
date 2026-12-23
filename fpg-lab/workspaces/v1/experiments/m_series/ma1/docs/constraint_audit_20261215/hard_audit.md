# MA1 hard-constraint audit

## Scope and evidence

This is a constraint-by-constraint audit of the active **initial layout** model, not opening placement. Source is the implementation at `5a1890bdb8a90d78ca018c943446d693ea932246`, unchanged by documentation commit `8ca1cbf3c6b677981b59ee9d41060836133bcee6` on `feature-a`. The two saved, compiled profiles are in `inputs/103_snapshot.json` and `inputs/108_snapshot.json`; the benchmark captures their effective profiles after current MA1 preparation.

Every default-registry hard constraint, all three MA1 substitutions, and structural model invariants were inspected. The registry has **14 hard-constraint keys**; the two saved profiles configure 12, one of which is a no-op because a veranda is present. There are no policy removals, relaxed dimensions, reduced coverage, coarser coordinates, or symmetry restrictions in the candidates below.

Measured construction counts come from `runs/dev_103_s19_w1_baseline/result.json` and `runs/dev_108_s19_w1_baseline/result.json`. They count pre-presolve variables/constraints introduced in actual builder order. Shared helpers are charged to their first consumer. These counts locate model complexity; **they are not a per-rule runtime profile** and a smaller model does not by itself imply faster search.

Case 103: 13 candidate rooms, 100 × 148 solver units, 6,877 variables and 12,947 constraints. Case 108: 15 candidate rooms, 99 × 169 units, 9,203 variables and 17,464 constraints. Both permit 1–3 hallways, retain 0.1 m coordinate resolution, and require at least 80% floor coverage.

## Every hard rule

Counts below are `new variables / new constraints` for cases 103 and 108.

| Key and active implementation | Exact behavior to preserve | 103; 108 | Performance assessment and action |
| --- | --- | --- | --- |
| `bathroom_hallway_shared_wall` — Core | For each ordinary bathroom, total hallway contact outside the largest permitted set of sides must be within the allowance. With the saved profile, one main side is exempt and up to 10 units of extra contact are allowed. This is not simply “no more than one touching side.” | 77/102; 77/102 | Opposite faces recompute the same projection. Shared projection/contact construction can be reused without changing the top-side allowance. Geometry review owns that candidate. Retain the exact maximum-of-subsets rule for configurable 0–4 sides. |
| `aspect_ratio` — **MA1 RoomShapeConstraint** | Core directional width/length ratios for ordinary rooms and garage; garage minimum length 48 units. Veranda can select either long-axis orientation with the same 1.2–3.5 ratio; a vertical veranda must satisfy side exposure when enabled. | 125/272; 145/316 | Ordinary ratio rows are already compact linear inequalities. Most auxiliary cost here comes from veranda exposure, not division. Keep ratio semantics and rounding. Sharing exposure helpers is appropriate; removing an orientation or forcing a preferred orientation would reduce capability. |
| `room_relations` — **MA1 RoomRelationships** | Core hard ID-based AND/OR contacts, minimum overlap 10. Veranda–living contact must fit the configured entrance (14 here). Kitchen and dining reach living directly or through one hallway. Dining must contact a kitchen directly or via one hall where the chosen contact points are within 40 units Euclidean distance. | 193/691; 218/788 | Existing adjacency cache already reuses pair/threshold witnesses. The route has two unconditional square products per kitchen–dining–hall combination. `route_hull` replaces only this circular distance encoding with an exact integer polygon. No Manhattan/Chebyshev approximation, different threshold, or route removal. |
| `attached_bathroom_pairing` — Core | Each present attached bathroom geometrically shares a qualifying wall with exactly one bedroom; each bedroom serves at most one. A false pairing literal must forbid qualifying contact, so ordinary one-way adjacency is insufficient. | 75/205; 200/542 | `pairing_compact` replaces equality built from two inequalities and an AND with direct two-way equality; reuses the two overlap tests per axis across opposite faces. Exact contact drops from 25 to 13 Boolean auxiliaries and 67 to 39 defining constraints per pair. Policy and identities stay unchanged. |
| `minimum_coverage` — Core, moved last by effective profile | Sum of actual room areas is at least `ceil(floor_area × 0.8)` in these cases. Optional absent halls have zero area. | 0/1; 0/1 | Already one linear row. Retain. A derived bound can tighten soft dead-space auxiliaries, but the rule cannot be weakened or assumed when absent/disabled. |
| `hallway_connectivity` — **MA1 HallwayConnectivity** | Each present hallway contacts living directly or one other hallway that itself directly contacts living; it must also contact a non-anchor, non-hall destination. Longer hallway chains are not equivalent. | 69/246; 84/303 | Uses cached adjacency plus cheap Boolean path witnesses. Replacing this depth-limited policy with general graph connectivity would change capability. Existing witness model is suitable; share exact geometry, not policy. |
| `hallway_dimensions` — Core with compiled MA1 sizing | Each present hallway chooses one orientation; absent halls choose neither. Corridor width is 10–12 in these saved profiles. Long span is at most half of the non-hallway room envelope in that axis. Optional legacy maximum length is separately enforced only if configured. | 24/39; 24/39 | Both non-hallway axis envelopes are identically reconstructed for every hall. `hard_cleanup` computes each envelope once per application. At 3 halls this removes 12 variables and 12 constraints; at H halls, 6(H−1) of each. Do not replace the non-hall envelope with floor extent. |
| `hallway_shared_wall` — Core | Actual coincident-face contact between every hallway pair is at most 20 units. Offset parallel halls with no shared face are not constrained by this rule. | 36/60; 36/60 | Four contact orientations use two interval projections. Geometry helper reuse is valid. Applying overlap limits without face coincidence would reject valid layouts. |
| `exterior_wall_exposure` — Core | Rule tree and match counts require real outward visibility, not just contact with the overall floor boundary. Full-side exposure, a continuous back opening, and negative exposure predicates are distinct. | 3,724/7,456; 5,246/10,500 | Dominant hard-rule construction cost: 54–57% of the complete model's variables and 58–60% of its constraints are charged here. Exact comparison reuse and a direct witness for positive continuous exposure are the substantive targets in the geometry audit. Negative predicates must remain fully reified. |
| `front_wall_setback` — Core | Garage and veranda front edge are within 30 units of the frontmost **present** room. Living uses 10 only when there is no veranda type in the specification. | 14/29; 16/33 | One presence-aware minimum envelope plus linear rows. Other envelope consumers could share the same exact definition, but the saving is small. Floor-front anchoring or ignoring absent rooms changes semantics. Retain unless a shared-envelope implementation is measured worthwhile. |
| `living_room_front` — Core | Without a veranda, living's outward-facing front exposure must be at least 40 units or the entire wall if shorter. | 0/0; 0/0 | Configured but intentionally returns without building constraints in both cases because a veranda exists. Cannot be blamed for these run times. Other profiles still need this rule and its continuous/full distinction. |
| `hallway_parallel_overlap` — Core | For each pair whose geometric width ≥ length, cap x-projection overlap at 40. For two width < length halls, cap y-projection overlap at 30. No face-touch requirement; offset parallel halls also count. | 36/60; 36/60 | Original adds each final cap twice, recreates each hall's orientation for every pair, and materializes exact pair-AND variables. `hard_cleanup` removes duplicated caps, reuses each hall's geometric orientation, and uses the two literals directly as enforcement conditions. This orientation must not be confused with the width-policy orientation. |
| `boundary_placement` — Core | Configurable room-type equality to a front/back/left/right boundary plus offset. | Not configured | Already compact linear equality per room. Keep supported but do not add or remove it to alter benchmark difficulty. |
| `fully_shared_wall` — Core **hard version** | At least a selected number of wall sides must have positive contact; the chosen side group must meet total uncovered-length tolerance, with optional adjacent-side arrangement. | Not configured as hard | MA1 uses this key as a **soft** preference instead. Removing or weakening its soft construction would change quality scoring. Exact equivalent soft formulations are assessed separately. |

### Exposure semantics of these actual inputs

The saved and current checked-in profiles use `bathroom_no_front_exposure` with `coverage="not_full_wall"`. That permits partial front exposure; it is not the newer `no_exposure` predicate. Likewise the exterior requirements in these snapshots use `full_wall`. This audit preserves the active source/profile semantics and does not silently implement a newer discussion of intended policy. A policy migration needs its own correctness decision and fresh matched baseline.

## Structural invariants and preparation

These are built before the configurable rules and cannot be disabled by a profile.

| Invariant or preparation step | Current formulation | Assessment |
| --- | --- | --- |
| Rectangular containment | Nonnegative x/y; x_end and y_end bounded by floor; end = start + dimension | Compact, exact. Retain. Tighter valid x/y bounds from dimensions are implied and commonly obtained by presolve. Any explicit tightening must account for optional zero geometry. |
| Required/optional room presence | Required `present=1`; hallway count range permits selected hallway candidates; absent candidates force x,y,width,length=0 | Retain ID and presence semantics. An absent room cannot be replaced by a mandatory zero-size interval: `NoOverlap2D` presence behavior matters. |
| Minimum dimensions and area | Present room dimensions/area meet prepared lower bounds; each area is exactly width×length; global area upper bound | `area_table` separately tests an exact finite structural tuple relation replacing the multiplication. It does not encode assumptions such as aspect ratio, coverage, or fixed hallway policy into unconditional domains. |
| Constrained width side | `RoomWidthAxis.X` restricts x width; Y restricts y length; ANY uses a disjunction that at least one span is at most max_short_side | Preserve axis-specific meaning. ANY does not mean enforcing a preferred orientation. Tuple candidate includes exactly the same disjunction. |
| Non-overlap | One native `AddNoOverlap2D` over mandatory/optional room intervals | Retain the global packing constraint. Replacing it with all-pairs Boolean disjunctions may lose global propagation and grow the model. No evidence justifies that replacement here. |
| Hallway minimum axes | Structural builder enforces both dimensions ≥10 project units when present | Retain separately from configurable hallway width policy and diagnose it as structural. |
| Hallway selection bounds | Linear min/max on hallway presence sum | Already compact. Ordering interchangeable hall IDs or fixing active hall count would alter IDs/diversity and is not an admissible optimization. |
| Initial hints / refinement tolerances | MA1 initial seed NONE. Existing-plan refinement can add positional/size hints and hard tolerances; bounds are relative to the current seed | Candidates preserve this distinction and do not eliminate future hint support. Refinement-quality comparisons must use the same starting geometry. |
| Scale and rounding | Integer coordinate grid; minimums ceil, maximums floor with existing tolerance; ratio coefficients rounded at configured precision | No coarsening. Candidate radius is the exact existing integer maximum length, and integer disk geometry is exact at each scale. |
| Preparation size compilation | Validates IDs/types/relations, positive dimensions, area compatibility; directional maximum area depends on width-axis choice | Python preparation is small relative to the timed solve. Structural integer domain reasoning is possible, but cannot import hard-policy assumptions into always-enforced preparation. |

The pre-rule base contributes 128 variables/185 constraints in case 103 and 148/211 in case 108. Mandatory area products can still influence propagation despite this small count; construction size is not a reason to ignore them.

## Implemented isolated formulations

All candidates are in `hard_candidates.py`. `install(mode)` installs one research hook and returns `restore`; `restore()` also restores all hooks. No production file is modified. Installation hooks are measurement scaffolding, not an acceptable production dependency.

### Exact integer travel-disk formulation: `route_hull`

Original route feasibility is the existence of integer contact points p and q such that `(px−qx)²+(py−qy)² ≤ R²`, with R=40 solver units here. For each integer x in [−R,R], construct the top and bottom integer disk points `(x, ±isqrt(R²−x²))`; their convex hull has 44 facets at R=40. Each facet is one integer linear inequality on the original endpoint difference, enforced by the same `via` witness.

Proof of equivalence: every disk lattice point lies on a vertical segment between the two enumerated boundary points, so it lies in their hull. The hull lies inside the Euclidean disk because the disk is convex and every hull vertex lies inside it. Therefore its lattice points are **exactly** the original feasible integer differences. This is not an outer polygon approximation. The unchanged endpoint-on-shared-wall inequalities and adjacency witnesses are retained. If `via=0`, no endpoint relationship is required in either formulation.

At R=40, each route loses two delta and two square variables and two nonlinear products, but gains linear facet rows. Larger row count may be worthwhile if propagation/search improves; it may also be slower. For R>10,000, the candidate deliberately falls back to the original formulation to bound model-construction effort while preserving capability.

### Exact bathroom contact: `pairing_compact`

For an equality e↔(u=v), two directly reified constraints `e⇒u=v` and `¬e⇒u≠v` are equivalent to the original construction from `(u≤v) AND (v≤u)`. The two overlap predicates for a vertical wall are identical on the left and right orientations and can be shared; the same holds for front and back horizontal projections. Four exact side literals and their exact union remain. Presence implications and one-to-one cardinalities are unchanged.

The candidate preserves the original overlap predicate itself; it does not attempt to “correct” or reinterpret the project's contact semantics while optimizing them. It cannot be substituted with the ordinary one-way adjacency witness where a false result has no geometric meaning.

### Repeated hard definitions: `hard_cleanup`

One per-call x and y non-hallway envelope replaces one of each per hallway. Exact hallway shape orientation is constructed once per hallway. `horizontal_pair↔fh∧sh` followed by a guarded cap is equivalent, after eliminating the pair variable, to the same cap directly guarded by `[fh,sh]`; the vertical case is analogous. Duplicate identical policy rows are omitted. All `context.require` policy guards are retained, and absent-hall orientation (0≥0) is unchanged.

The temporary span hook is intentionally confined to a single constraint application. For production, compute/cache the envelope in the owning typed context or pass the two already-built spans explicitly; do not retain global monkeypatching or per-process mutable caches.

### Structural area relation: `area_table`

Enumerate the exact allowed integer triples `(w,l,w*l)` satisfying the prepared min/max dimension bounds, area band, and X/Y/ANY width-side policy. Add `(0,0,0)` only for optional rooms. Replace `AddMultiplicationEquality` with `AddAllowedAssignments` on these three variables; keep original presence, interval, containment, and min/max rules. All geometry shapes in the original model have one allowed tuple, and every tuple satisfies the original structural arithmetic, so the projected solution set is the same.

Policies remain outside the tuple relation: no aspect ratio, minimum coverage, positional hint, hallway span, or other diagnosable rule is hoisted into unconditional data. The table is capped at 5,000 tuples per room; larger/degenerate domains use the untouched product formulation. `AREA_TABLE_STATS` reports which rooms used tables and how many tuples they contain. Tables can cause substantial presolve expansion or memory growth; this formulation requires measured acceptance and is not automatically preferable to multiplication.

## Correctness checks actually run

`hard_verify.py` writes `hard_verification.json` and is a bounded correctness probe, not a performance benchmark. It was pinned away from the parent's timed-solve CPUs.

- Exact disk predicate: all 8,462 tested coordinate points across radii 1,2,3,7,10,40 agree with direct squared-distance arithmetic.
- Higher coordinate scale: all 3,204 integer-x boundary/next-outside points at radius 400 plus 2,000 reproducible random points agree.
- Exact bathroom contact: for overlap thresholds 1,2,3, a combined original/candidate finite-domain model asserting disagreement is proven INFEASIBLE. Its domains include optional absent rooms and short spans; this checks both directions, not only acceptance of a few positive plans.
- Entire route helper: 32 pinned contact arrangements and enabled/disabled route cases agree, including 40-unit boundary examples that distinguish Euclidean from axis-aligned distance.
- Structural area tuples: 810 parameter combinations agree exactly with independent brute-force enumeration.
- Entire original/candidate room model: projected `(present,width,length,area)` solution sets agree across 18 combinations of X/Y/ANY width-axis policy, mandatory/optional presence, ordinary/narrow/infeasible area bands.
- Zero-minimum legacy domains explicitly fall back to original arithmetic.

These checks establish useful local evidence and support the algebraic arguments. They are not a proof of every application contract or a substitute for original-model acceptance of complete candidate plans. Performance results and any promotion decision belong to the parent benchmark report.

## Diagnostic and compatibility observations

`ModelContext.require` guards hard policy requirements during on-demand assumption analysis while leaving definitions unconditional. All candidates above preserve that distinction. The current MA1 `RoomShapeConstraint` overrides `apply` but does not redeclare `supports_assumptions` in its own class dictionary. The diagnostic runner checks that dictionary, so this class is currently treated as always enforced even though the parent class has an assumption-support attribute. This is an existing diagnostic limitation, not a proposed performance change.

Do not infer interchangeable rooms from type alone. IDs participate in explicit relations, hints, optional inventory, output identity, and evaluator behavior. Symmetry breaking that orders “same-type” rooms can remove meaningful layout diversity or invalidate identity-specific requirements. None was introduced.

## Source map

- `src/fpg_core/floor_plan_solver/model.py`: `_create_room_variables`, `create_model_context`, `apply_seed_policy`.
- `src/fpg_core/floor_plan_solver/builder.py`: unconditional invariants and actual hard/soft build order.
- `src/fpg_core/floor_plan_solver/preparation.py`: integer scaling, prepared room domains, relation and seed compilation.
- `src/fpg_core/floor_plan_solver/constraints/defaults.py`: complete registry inventory.
- `src/fpg_core/floor_plan_solver/constraints/h_*.py` and `constraints/room_specific/h_*.py`: all hard rules listed above.
- `src/fpg_core/floor_plan_solver/constraints/exposure_rules.py` and `exposure.py`: rule-tree meaning and visibility definitions, reviewed with the geometry audit.
- `fpg-lab/src/fpg_lab/experiments/m_series/ma1/constraints.py`: the three MA1 substitutions and route endpoint calculation.
- `fpg-lab/src/fpg_lab/experiments/m_series/ma1/sizing.py`, `flow.py`, and `runtime.py`: compiled settings, effective policy and selected input handling.
- `src/fpg_core/floor_plan_solver/diagnostics.py`: assumption activation and structural invariants.
