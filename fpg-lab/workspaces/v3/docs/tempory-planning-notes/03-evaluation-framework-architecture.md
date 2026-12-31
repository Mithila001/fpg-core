# V3 / T-04-A — evaluation framework architecture and initial scoring design

Status: planning proposal, not an implemented evaluator or a calibrated architectural standard. Builds on [01 — consolidated evaluation specification](01-consolidated-evaluation-specification.md) and [02 — domain architecture and data contracts](02-domain-architecture-and-data-contracts.md). Source baseline: v3 at 88e8d13d05c3d6284e0b64ed215b880ddb45dbac, retaining existing Core and V2. Scope: independent evaluation of supplied single-story residential layout and basic supplied openings; no solver, generation, repair, post-processing, AI integration or UI implementation. This document supersedes the deferred scoring/framework decisions in those notes, not their domain contracts.

## 1. Architectural objective

The evaluator is the authority over the submitted result, not the producer. It accepts a canonical candidate, trusted requirements and trusted resolved policy independently. A human, AI or other producer may create any supported rectilinear polygonal arrangement (including L-shaped rooms) and openings; the evaluation does not prescribe a solver, room order, hallway count, fixed rectangles, chosen building silhouette or fill ratio. The buildable region is supplied, not computed. The candidate cannot edit requirements, rules, weights, execution limits or applicability. Evaluation is read-only, deterministic within a versioned numeric/algorithm policy, and does not repair errors. It establishes only the specified properties of the nominal 2D floor plan, not construction or statutory approval.

Separate three questions:

1. **Admissibility**: is the input interpretable and is the trusted configuration valid?
2. **Mandatory validity**: are all applicable hard properties established? A counterexample is sufficient to reject; a timeout is not evidence of success or nonexistence.
3. **Architectural quality**: how well does an eligible plan fulfill preferences? Quality scores and mandatory validity are independent; an excellent score never compensates for an invalid opening, overlap, privacy failure or missing room.

The framework must produce stable machine-readable evidence in addition to scores. Scores alone rarely indicate how to improve a plan.

## 2. What to reuse from the existing project

Review of the existing source at the pinned v3 head (source paths below relative to src/fpg_core/; V2 snapshot and P-03-A provenance already documented in note 01):

| Existing implementation | Keep as an idea or policy reference | Do not import the assumption |
|---|---|---|
| floor_plan_scoring/manager.py, evaluators/base.py | Common evaluator interface; central group allocation and normalized evaluator weights; essential vs diagnostic projections | Critical scores folded into a scoring manager's group model; any policy where missing mandatory proof is equivalent to a skipped score. V3 has independent validity. |
| floor_plan_scoring/context.py | Shared lazily computed measurements and navigation per clearance | Core FloorPlan, generation-specific data availability and UI visualization payloads. |
| geometry_analysis/traffic.py | Opening-aware walkable geometry, wall subtraction/buffer, interior reference points, visibility graph, Dijkstra; penalty-aware route search | Treating one selected point or a finite/approximate graph search failure as universal nonexistence; assumed opening enums; unrestricted paths for mandatory privacy. Existing 3-unit clearance is a radius/margin, not corridor width. Existing buffer adds a small margin; document new tolerance rather than copying it. |
| floor_plan_scoring/evaluators/floor_traffic_quality.py | Per route-category distance/detour scores, 0.8/0.2 contributions, weighted averaging of categories | Silently omitting required destinations when no route can be established; using a generation-dependent scale or room pairing. |
| floor_plan_scoring/evaluators/private_zone_quality.py | Search for low-interference routes; living 30, dining 15, other 35 penalty reference; penalties capped at 100 | Assuming all actual occupants follow one path; giving private pass-through only a soft penalty when mandatory policy prohibits it. |
| floor_plan_scoring/evaluators/room_size_consistency.py | Ratio bands, linear violation penalties, spread = largest/smallest − 1; default full-penalty ratio delta 0.5 | Automatically adjusting policy because a particular candidate cannot attain it; comparing intentionally different requested size classes as if equivalent. |
| floor_plan_scoring/evaluators/room_relationship_quality.py | Proximity and cluster measurements, weighted rule averages | Treating adjacency or particular connection pairs as required for all plans; counting geometric closeness and walking distance as the same reward. |
| floor_plan_scoring/evaluators/architectural.py, room_placement.py; geometry_analysis/recesses.py, room_shape.py | Footprint, shape, exposure and placement measurements; thresholds documented in note 01 | Rectangular-bbox or solver reference rectangles, fixed silhouette, prescribed placement. |
| generation_defaults.toml and V2/P-03-A config | Proven room sizing, exterior, opening, recess, and routine path threshold references | Solver/refinement knobs, hallway generation counts, time/retry policies, post-process actions, implicit area fill target. |

The source is a reference, not an installed dependency. Copy only relevant reviewed numerical policy data and algorithms into the V3 workspace, adapting to V3 domain contracts. Record provenance for each imported value and all changed semantics. Do not rely on old scorer outputs as V3 ground truth; use examples to compare meaningful measurements.

## 3. Framework components and dependency direction

Refine note 02's proposed infrastructure/evaluation package:

    domain/                  # immutable input/output value types
    contracts/               # strict versioned JSON/TOML-facing DTOs, codecs
    configuration/           # resolve, validate immutable trusted policy
    spatial_analysis/
      geometry.py            # exact/robust predicates, canonical geometry
      topology.py            # wall ownership, exterior/interface spans
      room_regions.py        # usable core, width, area and branch measurements
      footprint.py           # union, voids, recesses, perimeter
      exposure.py            # directional exterior facts
      openings.py            # matched portals, widths and spacing
      navigation.py          # configuration-space, portal graph, route queries
    evaluators/
      input_integrity.py
      room_dimensions.py
      room_shape.py
      room_sizing.py
      footprint.py
      utilization.py
      exposure_placement.py
      openings.py
      circulation.py
      relationships.py
    engine/
      registry.py            # stable IDs, rule metadata, prerequisites
      context.py             # run-scoped read-only fact access/cache
      runner.py              # execution, blocked/error propagation
      aggregation.py         # validity, weights, coverage, score
      scoring.py             # pure reusable bounded score functions
    reporting/               # compact and detailed projections of same result

File names indicative, not a mandate to create empty modules. Prefer concern-specific reusable analysis functions over a generic utils dumping ground. Group modules by architectural concern and let rules share measurement functions, not directly call another evaluator's scoring logic. Domain does not import engine, serialization, policy loaders, Core or UI. Analysis derives facts and may depend on geometry backend; rule modules interpret facts with typed rule settings. Engine owns orchestration and aggregation. Reporting cannot recompute or change judgments. Experiments own filesystem settings, UI, persistence. No broad DI container, dynamic plugin discovery, CP-SAT, external generation service or strategy framework is necessary initially.

### Uniform evaluator contract

Use one typed common envelope; exact Python class syntax is implementation choice. Example conceptual interface:

    EvaluatorDefinition:
        evaluator_id, version, owned_rule_ids
        rule_definitions: classification, required fact keys, settings type
        evaluate(context, typed_settings) -> EvaluatorResult

    EvaluationContext:
        immutable candidate, requirements, resolved policy
        fact(key, parameters) -> FactResult[T]

    FactResult[T]:
        available(value, assurance) | unavailable(reason, subject_refs)
        | indeterminate(reason, bounds_or_evidence) | error(code)

    EvaluatorResult:
        evaluator_id, version, execution_status, rule_results
        optional local_score (derived by shared aggregation)
        measurement_refs and findings

Each RuleResult uses the contract in note 02: pass/fail for mandatory, measured for quality, not_applicable/blocked/error when relevant. Add excluded outcome for deliberately disabled quality checks, with a policy reason; zero-weight but enabled checks may still be measured. For indeterminate factual search use blocked with a reason code such as SEARCH_LIMIT or NUMERIC_UNCERTAINTY rather than inventing a score. Distinguish an evaluator completing with failures from failing to execute. Registry explicitly declares one owner per rule ID; duplicate/missing required owners are startup errors. A single evaluator can produce multiple findings on multiple subjects; it need not copy the full candidate or emit all geometry. An individual rule supplies local raw score 0–100, evidence/measurements and findings, never its global contribution. Shared aggregation computes local domain score and overall score from registered quality rules. No custom rule code chooses its own global weight or mutates another result.

### Execution sequence and dependency-aware behavior

1. Load and validate trusted requirements and policy (reject invalid trusted input distinctly). Decode candidate strictly. Malformed candidate produces structured candidate rejection, not geometry evaluation or policy repair.
2. Run independent inventory and geometry checks; collect safe errors even if other checks fail. Canonicalize only representational redundancies permitted by contract, never change geometry.
3. Build available geometric facts: rooms, wall topology, union/regions, exposure, matched openings. Invalid prerequisite invalidates only dependent facts. Opening overlap should not prevent independent room area calculation.
4. Run local rule checks and derive navigation once from valid portals and applicable traversable geometry. Evaluate clearance, mandatory access/privacy and then relevant route quality. No mandatory rule may depend on a quality score.
5. Evaluate remaining quality/informational rules where facts are available. Aggregate mandatory validity first; aggregate quality independently, then produce compact and detailed projections from identical results.
6. Release caches after run. Store versioned input fingerprints and semantic results for reproducibility, not hidden mutable shared state.

Use small, explicit prerequisite declarations per rule (not merely a global abort-on-error flag). A failed boundary check need not block local area, but invalid polygon blocks its geometry-dependent judgments. Invalid occupancy/portal topology must not create a plausible-looking route proof. Rule dependencies reference facts and trusted applicability, not arbitrary previous results. Cache by typed fact key plus all relevant parameters (clearance, allowed room set, route endpoints etc.) within a run; deterministic ordering by stable IDs, bounded resources and no reuse of stale candidate facts after an edit. Independent rules should not require a fixed order beyond their dependencies.

## 4. Registry and mandatory assurance catalog

Retain stable rule IDs from note 01. Contract errors (CT) are separate from architecture, though invalid candidate contracts prevent acceptance. All active H rules are mandatory; no weight. A rule with multiple required subjects passes only when every obligation passes. For a mandatory finding, report actual, limit, units, subject(s), witness/counterexample or explicit unknown reason. One canonical finding per physical violation; dependent checks can reference an earlier failure instead of repeating the same penalty/message.

| Evaluator / rule | Initial evaluation method and prerequisite |
|---|---|
| input_integrity CT-01 | Strict schema and trusted requirements/policy validation, finite bounded coordinates, supported units/type/version/orientation. Candidate decode error ≠ trusted configuration error. |
| IN-01, IN-02 | Compare requested identities/counts/type/allowed extras, unique IDs and resolved references, no self-links. No hallway count target. |
| IN-03 | Check explicit attached-bath ownership cardinality against requirements, owner must be bedroom. Actual connection graph checked by OP-05; no duplicate penalty for same missing connection. |
| GE-01 | Per-room validity, positive area, simple hole-free connected rectilinear ring and no collapsed edges; exact canonical predicate where feasible. |
| GE-02 | Room and opening contained by supplied buildable polygon (true polygon, not bbox); report outside extent/area. |
| GE-03 | Pairwise disjoint interiors, shared edges/points permitted; report overlap geometry. |
| GE-04 | Interior footprint has continuous positive-width spatial connectivity, not mere point contact; doors/actual functional reachability proven separately by CI-01/02. Apply role-specific exterior/garage policy. |
| GE-05 | Derive atomic boundary spans, merge collinear contiguous spans with same owners; each qualifying span one exterior or two distinct adjacent owners, no ambiguous topology. |
| room_dimensions DM-01 | Actual net nominal polygon area against resolved mandatory min/max (units squared); upper bound is not automatically a mere preference. No bbox or leftover repair allowance. |
| DM-02 | Verify connected usable primary core meeting trusted minimum size/clear dimensions; for ordinary rectilinear rooms a contained axis-aligned rectangle meeting required minimum dimensions is a sufficient witness. Define minimum functional region contract explicitly; if absence of such rectangle is not logically equivalent to policy, do not claim failure solely from a heuristic search. L-shaped extensions allowed. |
| DM-03 | Garage required vehicle-sized rectangle (initial 24×48 units) and contiguous usable access geometry to vehicle opening. No turning or structural simulation; use policy-specific vehicle access width. |
| DM-04 | Veranda useful connected depth/width; hallway clearance along necessary routes. Shared bottleneck facts with CI-05; avoid duplicate width finding. |
| footprint FP-01 | Union occupancy interior holes; compare to explicit trusted void allowance. Unused land outside building is not automatically a gap. |
| FP-02 | Actual exterior-connected recesses: mouth/branch width ≥10 units, depth/width ≤1, nesting ≤1 baseline. Decompose orthogonal exterior pockets with explicit mouth/section geometry; report unknown until method establishes complete relevant pocket enumeration. Never use a post-processing fill as evidence. |
| utilization UT-01 | Hard only if trusted area/coverage budget present; evaluate qualified occupied area with explicit included types and denominator. Otherwise N/A for hard rule, still report coverage informationally. |
| exposure_placement EX-01 | Continuous qualifying exterior spans ≥20 bedroom/kitchen, ≥10 bathroom/ensuite (units); use actual exterior boundary. No claim about sunlight or ventilation rate. |
| EX-02 | Under initial conservative policy no front-facing exposed bathroom exterior span; apply trusted front orientation, not candidate-provided direction. |
| openings OP-01 | Opening IDs/types/purposes/owner counts consistent with actual rooms/interface; exterior vs interior and allowed veranda interface explicit. |
| OP-02 | Positive straight segment lies fully on one matching contiguous qualifying wall span (no corner crossing or point-only contact). |
| OP-03 | Min/max width and end clearance per typed policy and role. Initial door 8, main 12, secondary 8, cased 9–25, ordinary end clearance 1, cased 0; windows 8 ordinary/5 bath, end clearance 1 (units). |
| OP-04 | Reject overlapping openings; check configured spacing including legitimate grouped-window exception to spacing, never to overlap. |
| OP-05 | No forbidden direct connection; ensuite connects only to owner bedroom, privacy-requiring room interfaces closable. Actual route existence independently in CI. |
| OP-06 | Exactly the required designated pedestrian entry role(s) with valid outside portal and usable transition, including veranda interface if present. An exterior door without physically reachable modeled interface is not evidence. |
| OP-07 | Required additional window/service/vehicle entry roles per trusted requirements; missing required item fails, not N/A. |
| circulation CI-01 | Entrance to each required interior functional room has qualifying geometric route via real portals. Garage role as defined by requirements; no automatic demand for an interior garage door. |
| CI-02 | Existence of an allowable entrance/living-to-communal/service route without prohibited private intermediate rooms; owner bedroom is legitimate intermediate for its ensuite. |
| CI-03 | Communal→eligible common bathroom plus each non-ensuite bedroom→at least one eligible common bath via allowed rooms. If a usable ensuite is proven, bedroom obligation exempted; unknown ensuite availability cannot trigger exemption. |
| CI-04 | Kitchen↔dining when both required/present: actual usable route and any trusted maximum path length. No required direct door, hallway count or single arrangement. |
| CI-05 | Width along necessary routes, including corridor bends/branches; evaluate route's corridor region with stricter clearance than ordinary doorway policy. Use shared DM-04 evidence and distinguish required corridor vs narrower legitimate doorway. |

DF-01, DF-02 and DF-03 remain deferred from note 01 (ventilation, richer construction/physics/accessibility, land calculation); DF-04 scoring portion addressed here, AI/UI integration still deferred. Rule thresholds from notes 01/02 retained unless explicitly marked new below. If trusted client promotes a preference to a mandatory obligation, represent that express requirement as a registered mandatory check with evidence, not a hidden score cutoff. Structural rules cannot be disabled by changing score weights.

## 5. Circulation and geometric assurance

Routing is a search problem, not generation. No room-adjacency-only proof. Use two layers:

- **Portal topology**: nodes/interfaces computed from validated traversable openings, including authorized exterior/entrance interfaces. Windows never portals. A topological cut in a complete matching graph is a sound counterexample to existence of a permitted route. Topology alone cannot prove positive clearance or distance. For privacy, restrict candidate path rooms according to each obligation before searching (remove forbidden intermediates; source/target exceptions explicit). Do not simply check the unrestricted shortest route afterwards.
- **Geometric feasibility**: construct configuration space for a walking body inside the union of eligible rooms with actual solid walls removed from traversable space; only actual door/passage intervals form cross-wall connections. A passage opening subtracts its specific wall span, not an entire shared boundary. Ensure continuity across portal and actual opening fit; door width, corridor width and walking-body clearance are different metrics.

Proposed initial pedestrian model: square footprint with side 6 project units (0.6 m), radius/half-width 3; nominal zero-thickness walls; use robust inward offsets/Minkowski difference of valid polygon and wall barriers, retaining all relevant connected components (not just largest). This is a computational residential proxy, not a code accessibility specification. The 10-unit hallway-clear-width requirement applies inside hallway travel regions; treat transitional doorway segments separately (8-unit door may be valid). Check connecting wide hallway regions through bends and actual portal transition; do not demand a 10-unit body pass an 8-unit doorway. Formalize the transition and corridor endpoint convention before activating CI-05. Require a consistent declared square-footprint orientation and numeric clearance semantics so width measured on axes is not confused with Euclidean disk diameter. Test flush/equality, narrow slivers and corner contact; do not discard zero-area boundary-center paths without policy agreement about positive clearance/tolerance.

The old WalkingNavigation derives buffered walls with door spans removed, chooses polylabel from largest walkable region, builds visibility edges between reference points and polygon corners and searches Dijkstra. Adapt rather than copy. For rectilinear space with a square footprint, a robust orthogonal decomposition/connected-region representation can support existential reachability; visibility graph over polygon obstacle vertices can support distance between specified points where assumptions hold. Define exactness/precision for chosen backend, and verify each witness against actual continuous free space. A complete finite representation can establish no route; conservative search missing a route only means indeterminate unless independent sound obstruction proof exists. Never confuse "one sampled center cannot reach" with "room cannot be used."

For mandatory reachability use accessible qualifying primary usable region(s) as existential destination sets, not a bbox centroid, arbitrary polylabel in an isolated fragment, or independent per-route anchors that silently teleport between disconnected parts. Where circulation moves within a room, model its actual connected free-space components; continuous paths across them must be verified. For comparable quality distances choose deterministic interior anchor in a qualifying reachable primary region (e.g. max-clearance point with stable tie-break), document tie-break and region choice; entrance endpoints are valid portal midpoints/interior transition points. If several required usable components exist, specify all-versus-any in rule metadata. Hard existence is not tied to arbitrary quality anchor. For a trusted distance maximum specify endpoint sets/anchor contract in policy; verified feasible route length ≤ limit proves satisfaction; failure requires a sound lower bound > limit or complete shortest-route computation. Straight-line separation can serve as lower bound but not proof of feasible route.

Route result contains source/target, restriction profile, clearance model, assurance (witness_verified / absence_proven / exact_distance_under_model / bounded / indeterminate), length/bounds, direct distance, traversed rooms, limiting portal/width, optional polyline or cut evidence. If exact length not established, distinguish feasible upper bound from shortest distance. Do not issue official measured quality score as though an approximate bound were exact; either score a declared reproducible heuristic metric (explicitly not optimality) or report score range/unavailable. Initial CI-06/08 prefer shortest feasible/least-interference paths under stated model, bounded searches with explicit uncertainty. Cache by endpoints, permissions, parameters and graph revision. For large candidates impose trusted limits on input sizes, graph vertices/edges, search work and report size; budget exceed = blocked/unknown, no architectural failure by itself. A square footprint in nominal 2D excludes door swings, furniture and real wall thickness; no physical accessibility claim.

## 6. Quality scale, reusable formulas and applicability

All raw quality scores are on 0–100 (100 = meets/exceeds stated preference; 0 = reaches configured zero-quality threshold), finite, higher better. Rule implementations return metric, unit, thresholds, subject IDs and raw scores, not weight-scaled scores. Bounds are validated centrally; nonfinite/out-of-range values are evaluator errors, not silently clamped. Clamp only mathematical preference functions at their defined endpoints. User-supplied preference targets and policy values must be trusted. Proposed initial formulas:

    clamp01(t) = min(1, max(0,t))
    decreasing(x, preferred, zero) = 100*clamp01((zero-x)/(zero-preferred))
      with zero > preferred
    increasing(x, zero, preferred) = 100*clamp01((x-zero)/(preferred-zero))
      with preferred > zero
    band(x, low, high, low_zero, high_zero)
      = 100 inside [low,high], increasing below low, decreasing above high
      with low_zero < low <= high < high_zero
    mean = arithmetic mean of applicable measured subject scores
    weighted_mean = sum(w*s)/sum(w) for positive applicable measured weights

When a band is absent, do not invent a target; N/A with reason. A required missing subject fails mandatory inventory; any dependent quality is blocked, not N/A. Optional absent types (e.g. no veranda) are genuinely N/A. If a mandatory failure is also the direct cause of a quality defect, reference it and either block the affected preference or report metrics diagnostically; do not convert it into a further implicit hard penalty. Distinct independent preference observations may still be measured; no official score on invalid plans.

Default each subject equal within a rule, then each category/pair family equal (unless configured otherwise); category averaging prevents more bedrooms/windows/route combinations dominating entire plan. Report minimum/worst score and offending subjects as well as mean; serious required defects belong in mandatory checks rather than an arbitrary mean/worst hard threshold. Do not normalize by observed candidate population, min/max across candidates, or generation history. No score for informational metrics. Quantities in project units (10 units = 1 m; 100 square units = 1 m²); percentages ratios 0–1 unless explicitly stated. Baseline preferred and zero thresholds below are initial calibration hypotheses, not new regulations.

### 6.1 Shape and room sizes

| Rule | Proposed raw measure/formula (all new thresholds marked provisional) |
|---|---|
| SH-01 usable proportions | For ordinary applicable rooms, choose maximum-area contained primary rectangle meeting configured minimum dimensions (stable tie-break by lower aspect ratio, then coordinates); aspect = long/short. decreasing(aspect, 2, 4) provisional. For specialty spaces (hall, garage, veranda) use their own functional criteria, or N/A this ordinary-room measure. Main usable core, not bbox, and no direct penalty for having L shape. Core rectangle is a quality proxy, not prescription for entire room. |
| SH-02 appendages | Analyze narrow appendages/branches outside connected usable cores using orthogonal decomposition and width/length facts. An appendage is a protruding branch connected via neck narrower than room's functional minimum dimension; exclude legitimate doorway threshold. For each branch decreasing(depth/usable neck width,1,3) provisional, weighted by branch area; cap rule by worst branch score blended 50/50 with area-weighted mean (provisional). No detected branch =100 only if analysis complete. Wide L-shaped wing isn't a defect. Uncertain branch classification = blocked, not arbitrary score. |
| SH-03 walls/turns | Collapse collinear vertices; compute share of room perimeter contributed by true short wall segments (length <10 units); decreasing(share,0.05,0.25) provisional. Ignore intentional opening subdivisions (not polygon turns). Report actual short spans; avoid separately counting same branch turns as SH-02 penalty. |
| SH-04 usable-area share | Connected usable coverage = union of qualifying contained minimum-size primary/usable core regions relative to actual area, with appropriate type dimensions, not merely eroded center area (which penalizes all edges). increasing(share,0.55,0.90) provisional. Narrow unusable slivers reduce share without rejecting usable L shape. Complete region enumeration or explicitly bounded/unknown metric required. |
| SI-01 preferred room-area band | For each room with explicit preferred min/max area separate from mandatory bounds, band(area, preferred_min, preferred_max, 0.75*preferred_min,1.25*preferred_max) provisional zero offsets; choose thresholds within relevant profile and avoid impossible goals. Absence of preference band N/A. Required bounds remain DM-01. |
| SI-02 relative area | Per relation use ratio of comparable room/group areas (mean within equivalent group; individual attached-to-owner relationship when configured); 100 in preferred interval; outside interval score = 100*clamp01(1 − absolute ratio violation/0.5). One-sided relations only penalize violating side. Mean by relation family. Historic bands below. |
| SI-03 comparable area spread | Within same requested size class/type (at least two) use largest/smallest − 1. decreasing(spread,0.5,1.0) bedrooms; (0.6,1.1) bathrooms. Other types no default repeated-type rule. Do not compare bedrooms deliberately assigned different size categories or silently relax thresholds based on candidate. |

SI-02 reference bands: common bath/bedroom 0.25–0.5 (compare representative comparable groups), bedroom/kitchen 1–2, dining/kitchen 0.5–1.5, bedroom/living 0.4–0.8, dining/bedroom ≤1, veranda/living ≤1, attached/common bathroom 0.8–1.5, kitchen/living and dining/living ≤1. Consolidate reciprocal rules. Resolve relevant groups using trusted requested categories; report ratio and group IDs. Do not require that all hypothetical pairwise ratios pass. A single configured representative living space is the reference, not a generation order index.

### 6.2 Footprint and utilization

| Rule | Proposed raw measure/formula |
|---|---|
| FP-03 perimeter complexity | Count true exterior turns after collinear normalization; subtract base 4 per supported main component and permit local ordinary offsets. Normalize excess-turn count by max(1, sqrt(occupied area)/100 units). decreasing(normalized excess,4,18) historical preferred/zero adapted to actual footprint; short step clusters (<10 units, depth >1 unit) reported as diagnostic, not a second independently weighted score. Reject only separate hard FP-02 violations, not all offsets. |
| FP-04 perimeter efficiency | Let A = occupied footprint area, r = larger/smaller extent of actual footprint bbox. Reference rectangle has area A and aspect r; P_ref=2*(sqrt(A*r)+sqrt(A/r)). Score decreasing(P/P_ref,1.2,1.8); report ratio. This measures perimeter excess for overall proportions, not a square-house mandate; compactness cannot compensate for bad proportions elsewhere. |
| FP-05 unallocated pockets | Reuse complete recess/void analysis; consider actual exterior-connected pockets bounded by occupied edges, not outside envelope or open ordinary yard. For valid shallow pockets, sum pocket area times severity clamp01((depth/width−0.75)/0.25) / occupied area. decreasing(weighted pocket ratio,0.02,0.10) provisional. No detected relevant pockets =100 if complete. Hard illegal void/recess reported separately, no double penalty on official score. Intentionally allowed void documented/excluded. |
| UT-02 circulation-space share | Total hallway area / living area, decreasing(ratio,0.5,1.0). Zero hallways can score 100 when no hallway needed; required access checked separately. Report occupied-area share as metric; functional utilization owned by CI-07 so do not weight it twice. |
| UT-03 living share | Living area / qualified house occupied area, band(share,0.12,0.35,0.04,0.65). Initial denominator includes interior residential functions and circulation, excludes exterior veranda and garage; record actual included types. No living required/present blocks dependent score if inventory failed. |

UT-01 reports envelope coverage and qualified building area even when no explicit target exists, but must not reward filling the entire permitted space. Distinguish footprint area, indoor area, covered/semi-outdoor and envelope area. FP-03/04/05 capture separate but correlated properties; keep modest combined domain weight, verify calibration with intentional L shapes and courtyard examples.

### 6.3 Exposure and placement

Trusted front/rear directions and actual occupied extent used, not generation origin or permitted envelope as forced building size. Project exposure into cardinal directions with actual qualifying exterior spans. Setback is distance from frontmost occupied extent along front-normal axis. If approach context legitimately absent, direction-dependent preference N/A; if required context missing, trusted policy error.

| Rule | Proposed raw measure/formula |
|---|---|
| EX-03 rear exposure | Kitchen or circulation rear-facing continuous qualifying wall span: increasing(max eligible span,0,10). Score opportunity, not installed rear entrance. If rear access explicitly required, separate mandatory access obligation applies. |
| PL-01 approach-oriented placement | Per present living/veranda/garage, decreasing(front setback, preferred, zero): living 10/30, veranda and garage 30/60 units provisional (historical preferred refs). Require trusted approach orientation; do not require full front wall or exact location. No double vehicle-access validity score. |
| PL-02 kitchen rearward | Ratio of kitchen area in rear half of actual occupied longitudinal extent: increasing(share,0.25,0.75) provisional. Distinct from EX-03 actual exposed span; no hard rear-half restriction. |
| PL-03 bath and dining placement | Bathrooms: increasing(front setback,0,20); dining: increasing(longest qualifying exterior span,0,20). Average by applicable family. Hard front-facing bath restriction unchanged; this preference concerns setback even when not directly exposed. |

### 6.4 Opening quality

Use only geometrically/semantically valid supplied openings, not generated placements. Window horizontal width is a proxy for light/air opportunity and does not establish ACH. Historical counts guide width targets, not hard caps.

| Rule | Proposed raw measure/formula |
|---|---|
| OP-08 window provision | For each eligible bedroom/living/kitchen/dining, increasing(total valid window width,0,16 units); common/attached bath 0/5; hallway 0/16 only when qualifying exterior exposure ≥50. Garage/veranda no default. Wide glazing may fulfill target without exact count; actual exposure availability not an excuse for missing mandatory window. No required window but zero eligible windows =0 for applicable room preference, not N/A. |
| OP-09 positioning | For each door/window measure end clearance and longest remaining continuous usable wall segment; ordinary opening preferred clearance 5 (min 1), bath window 2 (min 1), cased passage 1 (min 0). increasing(actual smaller end clearance, minimum, preferred) when minimum < preferred. Blend 70% clearance and 30% remaining wall span share increasing(share,0.10,0.40) provisional; use only applicable wall-use types, exempt appropriate wide public passages from remaining-wall preference. No exact corner rank or forced centering. This does not re-score mandatory clearance failure. |
| OP-10 redundant openings | For each comparable room/pair, identify entrances/passages beyond distinct usable route needs (same pair/same interface and no demonstrated distinct function, including relevant approach or circulation route). Report per-room door counts as diagnostics with old caps as cues, not violations. Score decreasing(redundant valid pedestrian openings / total applicable openings,0,0.5) provisional. A loop or second door serving a distinct route is not automatically redundant; if usefulness cannot be established by specified proxy, mark unknown instead of arbitrary classification. |
| OP-11 communal passage quality | On valid existing public-to-public interfaces where cased connection is functionally suitable under policy, increasing(clear opening width,8,15 units) provisional; score actual existing functional interface, not number of openings. A closable door for legitimate privacy/use is allowed; do not demand a particular pair, passage count or new direct adjacency. N/A when none suitable. |
| OP-12 entry orientation/service | Main entry towards permitted approach/qualifying exterior front: 100 when suitable, otherwise decreasing(front setback,0,30) capped at 50 if not approach-facing (provisional). Optional existing service entrance: blend 50% rear-facing suitability and 50% decreasing(usable access route to kitchen,50,100 units); no optional service entrance means that submetric N/A. Main entry validity owned by OP-06. |

### 6.5 Circulation and relationships

CI-06 route categories (units; historical preferred/zero except new communal bath category):

| Category | Preferred / zero length |
|---|---:|
| living → each bedroom | 80 / 160 |
| each unordered bedroom pair | 80 / 160 |
| bedroom → kitchen | 100 / 200 |
| non-ensuite bedroom → nearest eligible common bathroom | 50 / 100 |
| kitchen → dining | 50 / 100 |
| living → dining | 50 / 100 |
| veranda → living | 60 / 150 |
| veranda → kitchen | 100 / 200 |
| living → nearest eligible common bathroom | 50 / 100 (new provisional) |

For each route evaluate privacy-compatible shortest or declared verified feasible distance using fixed endpoint contract (§5); detour = path length / straight-line distance between same endpoints (if zero direct distance, detour N/A only for that metric, not length). Proposed score = 0.8*decreasing(length, preferred, zero) + 0.2*decreasing(detour,1.3,2.5). If only length legitimately applicable, use length alone. First mean over routes within family, then weighted mean across configured families (equal weights initial). Required target missing/route unavailable cannot vanish through averaging. An unreachable optional quality route with proven impossibility can score 0 if its connection expectation is applicable; indeterminate route blocked. No generated house-size scaling in initial profile; optional future explicitly configured scale with fixed bounds, because dynamic scale can reward unnecessarily oversized plans.

| Rule | Proposed raw measure/formula |
|---|---|
| CI-07 hallway usefulness | For each hallway free-space component, identify area serving valid entrance-to-required-room and relevant routine routes; a usable loop or alternative path is not by itself waste. Initial conservative proxy: route/portal network serving distinct endpoints, with side branches that reach no distinct functional destination marked unused; estimate redundant branch area against hallway area. decreasing(unserved branch area share,0.05,0.35) provisional. Zero hallways N/A. Must define complete/proven branch classification before scoring; no assumption one shortest-route sampling covers actual use. Total hallway cost owned by UT-02. |
| CI-08 through-traffic | On applicable private/communal routine trips search an admissible route minimizing cumulative intermediate-room entry penalty, tie-break shortest length; hall 0, dining 15, living 30, other permitted functional room 35, veranda intermediate 100 unless allowed approach interface (then 0). Cap distinct-room penalty at 100; endpoints excluded, forbidden private transit eliminated from graph, never merely penalized. Score =100−penalty; average by route family. Report route and room penalty facts, not predicted real-world traffic. |
| RE-01 functional proximity | Shortest boundary-to-boundary geometric distance kitchen–dining and living–dining, decreasing(distance,10,75). This measures spatial grouping, not traversable distance; lower weight to avoid double reward with CI-06. |
| RE-02 clusters | Mean pairwise geometric center/representative-point separation within communal group (living,kitchen,dining where present) and bedrooms; decreasing(mean,75,150 communal or 65,130 bedroom). Use deterministic primary-region anchor consistent with analysis; at least 2 rooms per group. Report each pair; no prescribed private zone or barrier. |
| RE-03 veranda/garage relationships | Use geometric nearest-boundary distance (distinct from routine path quality) for applicable veranda–living and garage–service relationship; decreasing(distance,0,30 veranda/living; 5,40 garage/living; 15,60 garage/kitchen; 5,35 garage/veranda), provisional thresholds from candidate circulation references. Garage quality uses best applicable service relationship, not all required simultaneously. Explicitly required pedestrian access remains a mandatory check; proximity is not proof of usable access. |

Search limits, shape/recess/branch definitions and requested-room size-band feasibility must be resolved and tested before claiming these scores reliable. Do not fill missing numerical values with 100; mark incomplete. All quality formulas are starting hypotheses. Retain raw measurements so policy can be recalibrated without changing geometry algorithms.

## 7. Central weights, normalization and policy configuration

Proposed initial global quality allocation (relative weights, sum 100 merely for readability). Mandatory-only evaluators are not included. Each quality rule has one domain owner. Weights can be altered by authorized operator via TOML; no producer input controls them.

| Quality domain / evaluator ID | Global weight | Local rule weights (relative) |
|---|---:|---|
| room_shape | 12 | SH-01 30, SH-02 30, SH-03 15, SH-04 25 |
| room_sizing | 13 | SI-01 40, SI-02 35, SI-03 25 |
| footprint | 16 | FP-03 35, FP-04 35, FP-05 30 |
| utilization | 9 | UT-02 55, UT-03 45 |
| exposure_placement | 12 | EX-03 25, PL-01 30, PL-02 20, PL-03 25 |
| openings | 12 | OP-08 35, OP-09 20, OP-10 15, OP-11 15, OP-12 15 |
| circulation | 18 | CI-06 50, CI-07 20, CI-08 30 |
| relationships | 8 | RE-01 25, RE-02 35, RE-03 40 |

These weights are deliberately provisional, not fitted to data; give circulation highest preference weight but keep mandatory privacy/reachability independent. Relationship proximity has lower weight because it overlaps partially with path quality; utilization owns area, circulation owns usefulness. Do not use negative weights. Configure rule and domain weights relatively; operators need not rescale others after changing one. Weight zero excludes quality contribution but can still permit diagnostic measurement. Explicit enabled=false quality rule disables execution, reported as disabled (not N/A); mandatory structural rules cannot be disabled via scoring policy. A policy with no positive enabled quality allocation may intentionally run validity-only; quality_score=null.

For each domain D, let A be enabled, positive-local-weight quality rules established applicable; N/A and explicitly disabled/zero-weight are excluded. A blocked/error rule of unknown applicability remains unresolved, not safely excluded. Compute:

    local_score[D] = sum(w_r * s_r) / sum(w_r)   # complete applicable measured rules
    overall = sum(W_D * local_score[D]) / sum(W_D)
    effective_group_weight = W_D / sum(W_D)
    effective_rule_weight = effective_group_weight * w_r / sum(w_r in D)
    contribution_points = effective_rule_weight * s_r

Only genuinely N/A or excluded domains drop from denominator. An unfinished positive-weight domain cannot disappear and inflate result. Report configured weights, normalized weights, contributions and count/weight coverage. Initially require all active applicable positively weighted rules measured for an official score; allow an explicitly provisional partial score based only on measured set (optional, label measured-only with coverage and never use for acceptance). Alternative more honest interval: assuming unknown applicable values 0..100, compute lower/upper over fixed known applicability; if applicability uncertain omit interval or compute an explicit conservative bound. Avoid excessive precision; store full numeric precision, round presentation only (e.g. 1 decimal).

Example: if 2 domain scores of 80 and 60 have relative weights 12 and 18, aggregate = (12×80+18×60)/30 = 68. If second is legitimately N/A, score =80 with reported reduced applicability. If second is blocked, official quality unavailable, not 80. If a mandatory bathroom access check fails, validity invalid regardless of quality.

Validity aggregation:
- Known applicable mandatory FAIL → invalid even if others blocked.
- No known fail but at least one mandatory unresolved/error/blocked → undetermined.
- Every mandatory applicable check proven PASS and all remaining mandatory checks proven N/A → valid.
- Candidate malformed → invalid input/candidate rejection; no invented quality. Invalid trusted policy/requirements or execution failure has distinct status, not architectural judgment. Validity does not depend on optional quality completeness.
- Official quality_score emitted only for valid plan with complete applicable weighted quality. Quality status: complete / partial / unavailable / not_requested (and optional provisional score separate). No score threshold for validity unless explicitly modeled as a new trusted mandatory requirement, which is not proposed here.

### TOML organization

One policy TOML default per experiment, typed schema with clearly separated mandatory thresholds, targets and scoring. This is the operator's control surface, not a UI requirement. Reuse notes 01/02 room types, size classes and dimensions. No old solver/refinement/opening-placement settings. Illustrative fragment; not a complete runnable config:

    schema_version = 1
    profile_id = "residential-default"

    [room_sizes.bedroom.medium]
    min_area = 1100
    max_area = 1500
    min_usable_width = 25
    # preferred_min_area / preferred_max_area optional and distinct

    [rules.inward_recess]
    min_width = 10
    max_depth_to_width = 1.0
    max_nesting = 1

    [rules.circulation]
    pedestrian_footprint_width = 6
    hallway_clear_width = 10 # one authoritative setting; do not duplicate in room_sizes

    [openings.interior_door]
    min_width = 8
    min_end_clearance = 1

    [scoring.weights]
    room_shape = 12
    room_sizing = 13
    footprint = 16
    utilization = 9
    exposure_placement = 12
    openings = 12
    circulation = 18
    relationships = 8

    [scoring.rules."CI-06"]
    enabled = true
    weight = 50
    distance_weight = 0.8
    detour_weight = 0.2
    preferred_detour = 1.3
    zero_detour = 2.5

    [scoring.rules."CI-06".routes.living_to_bedroom]
    weight = 1
    preferred_length = 80
    zero_length = 160

    [scoring.rules."FP-04"]
    enabled = true
    weight = 35
    preferred_perimeter_ratio = 1.2
    zero_perimeter_ratio = 1.8

    [scoring.rules."SI-03".bedroom]
    preferred_spread = 0.5
    zero_spread = 1.0

    [scoring.rules."CI-08".intermediate_room_penalties]
    hallway = 0
    dining = 15
    living = 30
    other_permitted = 35
    veranda = 100

Use registry-backed typed per-rule settings, not executable expressions in TOML. Unknown IDs/fields, nonfinite/negative weights, invalid threshold order, contradictory required limits and missing applicable settings fail configuration validation. Validate local/global weight semantics and numeric precision; reject impossible preferred/zero ranges instead of division by zero. Explicit trusted overrides are versioned and resolved before execution, with hash/revision and source provenance. No duplicate definition of same physical limit; note 02 hallway-width example consolidated into rules.circulation above, exact naming finalized during configuration implementation. Config should expose numerical thresholds for all quality functions (including blend weights and applicability parameters) and mandatory limits where safe, but not allow disabling fundamental geometry/trust invariants. Keep deterministic tolerances and resource budgets separate from architectural policy in typed runtime/numeric settings. Avoid automatically adjusting weights or thresholds to candidate characteristics or previous evaluation results.

## 8. Standardized compact and detailed result contract

Extend note 02, no AI-specific transport. A consumer gets predictable fields regardless of producer, rule or layout; data values vary, not envelope. The reporting layer works from a single immutable semantic report. Use structured failure codes, stable subjects/references and typed measured/expected quantities rather than long prose or individual schema per evaluator. Each rule owns formula/provenance; no score-only result hides evidence.

    EvaluationResult:
      schema_version, validity, input_status, execution_status
      quality_status, quality_score, optional provisional_score
      profile_id, policy_fingerprint, candidate_fingerprint,
      requirements_fingerprint, evaluator_revision
      coverage (mandatory counts, quality counts, weighted coverage)
      evaluators[], findings[], essential_metrics[], detail_index
    EvaluatorResult:
      evaluator_id, version, execution_status, local_score
      configured_weight, effective_weight, contribution_points
      rules[]
    RuleResult:
      rule_id, classification, outcome, score (quality only),
      applicability_reason?, measurement_refs[], finding_refs[],
      effective_weight?, evidence_status?
    Finding:
      finding_id, rule_id, code, severity, subjects[],
      actual?, expected?, unit?, message?, evidence_ref?
    Measurement:
      metric_id/name, value, unit, subjects[], method/assurance?

IDs stable by rule/code/subjects and deterministic occurrence key, so repeated iterations compare results even if list order changes. Subject refs use room/opening/requirement/footprint/route identity. Use a short stable message template, optional correction-relevant facts (deficit, offending segment, endpoint pair, permitted threshold). Avoid prescriptive coordinate edits; report issues, not how to generate. Measurements have finite typed numeric/string/enumerated values; no infinity, NaN, raw geometry objects, duplicate verbose narrative. Critical failures and all blocking reasons reference actual evidence; one primary finding may be referenced by multiple affected rule results. Distinguish severity (mandatory violation / quality issue / diagnostic) from rule outcome. Quantities with units explicit, limit structure min/max/target/range. Detailed projection supplies polygons, matched wall spans, path/cut witnesses or complete per-subject measurements when requested. No duplicate full candidate in reply.

Example compact projection (illustrative, not actual runtime output; hashes shortened here for readability):

    {
      "schema_version": 1,
      "validity": "invalid",
      "input_status": "accepted",
      "execution_status": "partial",
      "quality_status": "partial",
      "quality_score": null,
      "profile_id": "residential-default",
      "coverage": {
        "mandatory": {"pass": 23, "fail": 1, "blocked": 2, "not_applicable": 3},
        "quality": {"measured": 20, "blocked": 2, "not_applicable": 5, "excluded": 0}
      },
      "findings": [
        {"finding_id":"CI-03:COMMON_BATH_UNREACHABLE:bedroom_2",
         "rule_id":"CI-03","code":"COMMON_BATH_UNREACHABLE",
         "severity":"mandatory",
         "subjects":[{"kind":"room","id":"bedroom_2"},{"kind":"room","id":"bathroom_1"}],
         "message":"No compliant route to an eligible common bathroom.",
         "evidence_ref":"route-cut-1"},
        {"finding_id":"CI-06:ROUTE_BLOCKED:bedroom_2",
         "rule_id":"CI-06","code":"ROUTE_PREREQUISITE_FAILED",
         "severity":"diagnostic",
         "subjects":[{"kind":"room","id":"bedroom_2"}],
         "evidence_ref":"route-cut-1"}
      ],
      "detail_index":{"available":true,"findings_total":3,"findings_returned":2,
                      "truncated":true}
    }

Compact result includes validity, quality and coverage statuses, domain score summaries (when available), essential measurements (e.g. occupied/envelope area, count), mandatory failures/blocked reasons first, then largest actionable quality deficits ranked by stable priority/contribution loss, then other diagnostics only within bounded output. Every mandatory failure remains discoverable; if compact report truncated, include total/returned counts and stable references to full report. Do not silently omit unknown outcomes or hide failures due to token budgets. Detailed API/report projection returns all rule results including passes/N/A, per-subject measurements, evidence and configured/effective weights. Both projections have same score, coverage, policy and candidate fingerprints; they are not independent calculations. Transport, retrieval, UI pages, AI tool calls and iteration history are consumer concerns later.

## 9. Verification and phased follow-up

No code or tests created in this planning step. Proposed implementation sequence, after policy/geometry specification review:
1. Public contracts, typed policy loader, registry/result/status and aggregation with isolated pure scoring helpers. Verify output deterministic under input ordering, weight edits, N/A/blocked/error combinations, invalid always invalid regardless of scores, no hidden config mutation.
2. Geometry/topology shared facts and mandatory input/room/footprint/exposure checks. Fixtures: valid rectangle and unconventional L shape; bay within and beyond thresholds; nonrectangular envelope containment; isolated sliver; overlap; point contact; allowed unused land; trusted area max. Validate exact predicates and numeric tolerances on equality and near-boundary cases.
3. Opening validation and navigation. Fixtures: shared wall without door; wall-crossing window; invalid portal; bedroom pass-through with alternative valid route; unavoidable private transit; attached bath exemption requires actual route; 8-unit portal vs 10-unit hall; L-shaped narrow bend; disconnected free-space components; unreachable anchor but reachable usable region; explicit max distance; budget exhaustion = unknown. Validate geometric witness and completeness limits.
4. Quality features individually (start from reliable facts: area/share, width/count, distance; defer incomplete branch/recess algorithms until their actual semantics established). Verify score endpoints and monotonicity; identical semantic inputs give same scores; no arbitrary penalty for valid L shape/no hallway. Incomplete required rules mean undetermined, incomplete quality no official total. Calibrate weights and thresholds with varied valid/invalid intentionally constructed examples and compare alternative layouts, not against a solver's chosen rectangle.
5. Compact/detailed projections, representative hand-authored candidates and Lab integration later (separate launcher compatibility, canvas adapter and UI task). Keep Core/V1/V2 unchanged.

Open technical decisions: precise geometry backend/robust tolerance contract; usable-core/branch/recess enumeration and completeness; corridor transition model, portal semantics and distance endpoints; applicability for certain room relationship/opening quality metrics; exact preferred area bands and configuration defaults; resource limits, actual policy calibration and payload budget. Prototype measurements and fixtures resolve these before enabling rules as reliable mandatory assurances. No external standards, physical construction claims or measured performance established by this note.

The architectural principle remains: define boundaries and search for valid evidence, not generate a prescribed solution. Policy is controlled by the evaluator owner; creativity remains with the floor-plan producer.
