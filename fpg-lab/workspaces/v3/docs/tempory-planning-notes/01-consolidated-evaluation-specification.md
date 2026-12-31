# V3 — independent floor-plan evaluation: consolidated planning specification

Status: **proposed design for review; no implementation yet**  
Reference baseline: `85799d68522c35065b88b01114f401f48d059bfd` (main and v3 at investigation start).  
Scope: independent FPG Lab workspace; single-storey residential floor plans, 2D rectilinear room polygons, basic doors, open passages and windows.

## 1. Decisions and research question

Can a computational evaluator determine whether externally supplied coordinates and openings constitute a valid, usable and architecturally reasonable floor plan, without controlling how that solution was discovered?

Agreed:
- V3 is separate from V1/V2 and the released FPG Core. No runtime dependency on `fpg_core`, no copied Core snapshot, no changes to the stable Core or existing workspace logic as part of this planning task.
- The producer may be a human, AI, solver, or another program. The evaluator is unaware of its identity and never generates, repairs, relocates or post-processes the candidate.
- The trusted requirements specify a permitted construction boundary. The submitted footprint may take any supported shape within it. A rectangle, L-shaped building, or other valid rectilinear arrangement can pass.
- Arbitrary supported room polygons, including L shapes and branched circulation, must be evaluated on their actual geometry, not presumed rectangular components.
- Basic openings are now in scope. Connectivity is verified using submitted valid doors and passages, not inferred from touching walls. Advanced ventilation, furniture, structural design, building services, legal certification and multi-storey layouts are outside this phase.
- Architectural intent takes precedence over preserving old solver/search behavior. Existing rules may be merged, generalized, removed or newly introduced with explicit rationale.
- The authority controls criteria and configuration; the submitted plan cannot alter them.
- UI and AI integration are distinct later tasks. V3's computational framework is consumer-independent. A future Lab experiment has a page for paste/preview in the existing canvas and a page for evaluation results. Experiment ID remains undecided.

This document is a **planning reference**, not a construction standard or finalized implementation contract. Numerical values below are proposed or historical FPG defaults, not verified building regulations. No scoring weights, final schema, algorithm, external dependencies, or performance targets have been approved.

## 2. Consolidation method and semantics

Start with the property an existing rule attempts to protect. Consolidate equivalent properties into one owner. A rule should allow alternative arrangements if they satisfy that property. Do not treat a repair operation or generation-specific cap as a final-output condition unless its outcome independently matters.

Rule classes:
- **H** — mandatory: an applicable rule must pass for a candidate to be valid.
- **Q** — quality: a preference measured continuously when practical; poor quality is reported separately from hard invalidity.
- **C** — contract/administrative prerequisite: invalid or missing trusted inputs prevent a meaningful evaluation.
- **D** — deferred, not verified in V3 initial scope.

Every rule has a stable identifier, applicability, criterion, supporting measurements and finding subjects. Policy decides which configurable optional requirements apply. A hard requirement cannot be compensated by quality scores. Distinguish PASS, FAIL, NOT_APPLICABLE, BLOCKED/NOT_EVALUATED and ERROR. Never count an error or missing required evidence as success. Quality scores may be unavailable when prerequisites fail. A geometry failure should block dependent analysis, not necessarily unrelated checks (e.g. inventory counts).

### Input ownership and assumptions

Trusted specification / policy:
- Permitted construction region in the project coordinate system, front/road orientation and optional approach constraints. By default, the floor's x increases right, y increases from front toward rear (0 at reference front if origin so defined); canvas flips y, front displayed at bottom. Use 10 project units = 1 m; areas use squared units. A rotated trusted frame is possible later.
- Required room IDs or type counts, optional types/count ranges, size category or per-room limits, explicit associations if requested, optional building-area budget and optional mandatory relations/opening requirements.
- Versioned evaluator policy including tolerances and thresholds, independently selected by evaluator host. No candidate override of policy.
- The permitted envelope can be a previously prepared land-derived region or supplied directly. V3 does not need to run land preparation. Convex land limitation, setback computation and search for road-aligned usable rectangles belong to an external trusted preparation process. Containment is checked against the actual supplied permitted polygon, not its bounding rectangle.

Untrusted candidate:
- Stable IDs, room types and room polygons in consistent units; optional display names and permitted semantic associations.
- Openings with IDs, kind/purpose, geometry along a wall span and room ownership/reference. Distinguish ordinary door, cased/open passage, main entrance, optional secondary entrance, window. External interfaces must be explicit; a veranda may be modeled as an outdoor/semi-outdoor space with defined accessible outer boundary. Do not trust candidate-supplied wall ownership, area, adjacency, score or exposure alone; derive and verify them.
- Derive the occupied footprint from the union of room/usable circulation polygons. If the format optionally supplies a declared footprint, verify equivalence. Outside the union is unallocated exterior, not automatically a flaw. Explicitly model genuinely intended courtyards/outdoor spaces only if trusted requirements/policy support them; otherwise internal holes fail.
- Use a documented 2D abstraction: room boundaries represent nominal wall lines shared by adjoining rooms; no separate wall-thickness model in initial scope. Boundary-only adjacency is not traversability. Basic opening width and geometry do not establish actual physical construction, furniture clearance, accessible door operation, or fire egress compliance.
- Normalization may canonicalize representation (ring winding, closing duplicate, redundant collinear points) with no spatial change. Never snap, union distinct rooms, shrink, repair self-intersections, or otherwise silently change submitted geometry. Reject ambiguous/degenerate input.

## 3. Consolidated catalog

The tables define what to evaluate, how to determine satisfaction and what evidence to report. H/Q assignments are proposed V3 defaults, subject to later review; explicit trusted client requirements can make particular preferences mandatory.

### A. Contracts, inventory and geometric integrity

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| CT-01 | C | Candidate/spec schema, finite coordinates, supported types, units, policy and orientation are valid. Trusted region is simple, positive-area and nonempty. | Field path, unsupported value, geometry reason. |
| IN-01 | H | Required room IDs/types/counts exist, optional counts are allowed; no unexpected rooms unless specification permits. | Missing/extra IDs or counts per type. |
| IN-02 | H | Unique stable IDs; references resolve; no placeholders, self-links, or stale links. Names are display labels, not identity. | Duplicate IDs, unresolved references. |
| IN-03 | H | Every attached bathroom belongs to exactly one bedroom and is associated with no second bedroom; each bedroom has at most one attached bathroom unless explicitly allowed. | Owners, missing/extra associations, verified opening connections. |
| GE-01 | H | Each room is one simple, positive-area, connected, hole-free rectilinear polygon. Proper canonicalization may remove representational redundancies; reject self-intersection, collapsed edges, nonfinite coordinates, unsupported holes. | Room, edge/vertex, defect type, area. |
| GE-02 | H | All occupied spaces and openings are contained inside/on the trusted permitted region. | Outside area, geometry/extent, affected IDs. |
| GE-03 | H | Interiors of separate rooms do not overlap; shared boundaries and point touching are allowed geometrically (but not necessarily functional). | Room pair, overlap area and location. |
| GE-04 | H | Main interior dwelling forms one connected occupied component through qualifying boundaries and actual circulation; disconnected separate structures are unsupported unless an explicit future policy permits them. Outdoor/semi-outdoor areas are treated according to their declared role, not a second internal dwelling. | Components, IDs, connection evidence; connectivity by doors is owned by CI-01/02. |
| GE-05 | H | Nominal wall topology is unambiguous: each wall segment has one exterior owner or two distinct adjacent owners; no opening on a point contact or invented wall. | Segment, owners, wall kind; blocked if invalid geometry. |

Suggested initial inventory baseline from Core: living and kitchen exactly 1; bedroom 1–5; common bathroom 1–3; attached bathroom 0–5 and no more than bedrooms; dining/veranda/garage optional 0–1 each. These are configurable residential profile defaults, not universal counts. A trusted request can require exact rooms. Hallways 0 or more as functionally needed; do not auto-add mandatory hallways or count arbitrary polygon partitions as different rooms. Retain bounded input size as an execution resource limit, separate from architectural validity.

### B. Room dimensions and usable geometry

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| DM-01 | H | Actual room polygon area meets its trusted minimum. If the request imposes a strict maximum, enforce it here too. | Actual area, limit, shortfall/excess. |
| DM-02 | H | Each habitable/functional room contains a connected usable primary region satisfying required minimum dimensions. Check actual clearance and usable region, not bounding-box width. | Usable region, minimum width, limiting segment, feasible witness or shortfall. |
| DM-03 | H | Garage provides a contiguous usable vehicle-sized region meeting minimum width and length and an unobstructed vehicle access edge if garage use is required. | Usable rectangle/path witness or deficit. Basic geometric accessibility only, not vehicle turning simulation. |
| DM-04 | H | Veranda has adequate contiguous usable depth/width; hallway has continuous usable walking clearance along necessary routes. No mandatory rectangular orientation. | Relevant region or bottleneck, required vs actual. |
| SH-01 | Q | Ordinary rooms have reasonable usable proportions and avoid excessively thin or elongated main areas. | Usable core proportions, elongation, compactness. |
| SH-02 | Q | Avoid deep/narrow appendages, small blind branches, fragmented projections and excessive internal turns. L shape itself is not a defect. | Identified appendage/branch geometry, width, depth, proportion, area contribution. |
| SH-03 | Q | Avoid unnecessary short residual wall segments and excessive shape complexity; count true turns rather than collinear vertices. | Short-wall lengths/locations, complexity measurements. |
| SH-04 | Q | A room's usable area is not artificially inflated by unusable strips; report usable share alongside total area. | Usable area ratio and unusable parts. |
| SI-01 | Q | Room areas are reasonably within desired size band, including preferred upper limits unless explicit maximum assigned in DM-01. | Area deviation relative to desired range. Avoid charging same mandatory failure twice. |
| SI-02 | Q | Room sizes are proportionate across functional types; the primary living space has adequate prominence. | Relevant compared/reference areas, ratio and range. |
| SI-03 | Q | Rooms of same type have reasonable size consistency when not intentionally assigned different size requirements. | Area spread among comparable rooms. |

**Initial sizing reference** (m², widths m; use squared project-unit conversion):

| Type | Min usable dimension | Small | Medium | Large |
|---|---:|---:|---:|---:|
| Bedroom | 2.5 | 8.5–11 | 11–15 | 15–20 |
| Living | 2.5 | 9.5–14 | 14–22 | 22–32 |
| Kitchen | 1.8 | 5.5–8 | 8–12 | 12–18 |
| Dining | 2.5 | 8.5–11 | 11–15 | 15–20 |
| Common bathroom | 1.5 | 2.25–3.5 | 3.5–5.5 | 5.5–8 |
| Attached bathroom | 1.5 | 2.25–3 | 3–4.5 | 4.5–6.5 |
| Garage | 2.4 width, 4.8 length | 11.52–16 | 16–20 | 20–26 |
| Veranda | 1.5 depth | 3–5 | 5–9 | 9–14 |
| Hallway | 1.0 clear width | n/a | n/a | n/a |

Raw generation sizing specifies 2.0 m² minimum for small bathrooms but compiler raises effective minimum to fit 1.5 × 1.5 m; hence 2.25 above. Old 1–1.2 m corridor width, 1.2 m² minimum area and category-specific segment lengths 2/3/5 m are references only; maximum width/length of an arbitrary hallway is not a hard requirement. Interpret 1 m as actual usable corridor width, not the entire polygon bounding box. Define a defensible clearance/usable core measure in technical design (e.g. erosion/offset and connected usable regions, maximal fit and bottleneck checks). Do not reject an L shape simply because a short edge exists. A large main region with unusable slivers may still pass minimum functionality while receiving poor shape quality, unless slivers prevent access/violate a required dimension. No hidden reference rectangle from a solver.

Relative sizes: consolidate paired reciprocal preferences as one interval to avoid duplicate scores. Starting reference from solver and evaluator: bathroom/bedroom 0.25–0.5; bedroom/kitchen 1–2; dining/kitchen 0.5–1.5; bedroom/living 0.4–0.8; dining/bedroom ≤1; veranda/living ≤1; attached/common bathroom 0.8–1.5; kitchen and dining each ≤ living. Existing final scorer compares largest compared room against smallest reference, but V3 should select relevant pair or group distributions intentionally, not silently penalize all combinations with the harshest pair. Historical same-type preferred spread: solver 20%, final evaluator 50% bedrooms and 60% bathrooms. Proposed starting quality references are the less prescriptive final thresholds; define the precise denominator and applicability before implementation (different requested size classes excluded).

### C. Building footprint and utilization

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| FP-01 | H | No enclosed unallocated voids inside the building unless explicitly allowed and labeled by policy. | Hole polygon, area, surrounding IDs. |
| FP-02 | H | Inward exterior bays must meet minimum functional width, maximum depth-to-width ratio and permitted branching/nesting; analyze the actual union footprint and actual exterior connection. | Recess mouth, branch/section geometry, width, depth, ratio, nesting. |
| FP-03 | Q | Avoid excessive degrees of perimeter complexity, crowded short steps and near-aligned fragmented walls. Allow deliberate ordinary offsets and wide shallow bays. | Exterior turns, local step clusters, short wall spans. |
| FP-04 | Q | Building perimeter is efficient for the occupied area and overall proportions. | Actual perimeter vs equivalent area reference (not necessarily square). |
| FP-05 | Q | Avoid inefficient unallocated pockets/open gaps among rooms; do not penalize intentional exterior or unused permitted land. | Defect regions, size, accessibility; distinguish courtyard/recess/ordinary exterior. |
| UT-01 | H | Respect any specified building-area maximum/minimum or coverage requirement with an explicitly stated denominator. | Occupied/qualified area and trusted limit. |
| UT-02 | Q | Avoid unnecessarily large circulation space relative to living/occupied area; evaluate usefulness as well as area. | Hallway area and utilization, ratios. |
| UT-03 | Q | Living space is proportionate to occupied house area. | Living area/share including definition of included room types. |

Initial recess reference: depth/width ≤1, minimum width 1 m, nesting up to 1. Earlier repair target 0.75 was stricter than final pass; retained as potential quality target, not a second hard requirement. Do not require filling all empty space. Existing exterior shape reference: short wall 1 m, significant step 0.1 m, local turn allowance 2, excess-turn preferred/zero 4/18 (scaled reference span 10 m), perimeter ratio 1.2 preferred, 1.8 zero; preserve as comparison data, not frozen formulas. Postprocess step-policy refs: side depth/segment threshold 1 m, max steps 2; rear 0.8 m/3; front 0.5 m/4. Leading edge alignment is a quality signal, not a forced silhouette. Existing coverage 80% is of solver-selected rectangular floor, not land envelope; do NOT impose it on permitted envelope. If a user requires a design-area target/budget, UT-01 applies. Living share 12–35% preferred, 4/65% historical zero limits; hallway/living ≤0.5 preferred, 1 zero. Avoid double-counting void/recess as coverage, footprint quality and hard-invalidity unless each measure has distinct purpose.

### D. Room placement and exterior exposure

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| EX-01 | H | Bedrooms and kitchens have enough continuous qualifying exterior wall frontage for functional exterior access/daylight; bathrooms and attached bathrooms have enough for appropriate ventilation opportunity. | Actual exposed continuous segments, maximum qualifying span, required span, room. |
| EX-02 | H | Bathroom privacy toward public/road-facing exterior is protected under the configured residential policy. Initial project baseline disallows front-facing exposed bathroom wall. | Front-visible wall segments, affected rooms, orientation. Avoid claiming actual visual privacy without additional data. |
| EX-03 | Q | Prefer useful rear exposure for kitchen or circulation; kitchen rear exposure generally desirable for service access. | Rear-facing continuous exposure, candidate door opportunity. |
| PL-01 | Q | Living/entrance/veranda/garage are conveniently placed relative to front/approach; garage satisfies mandatory vehicle-access geometry in DM-03 when required. | Directional position, setback from occupied front and approach distance, usable frontage. |
| PL-02 | Q | Kitchen is preferentially rearward rather than fully exposed to front. | Location relative to actual occupied extent, rear/front exposure. |
| PL-03 | Q | Bathrooms are reasonably separated from the entrance/front; dining benefits from exterior wall when available. | Setback, dining external frontage. |

Use actual footprint directional silhouettes and distinguish exterior boundary bordering the outside from enclosed void edges; do not just use permitted-envelope perimeter or room bounding boxes. Final evaluator reference continuous ext lengths: bedrooms/kitchen 2 m, bathroom 1 m, rear kitchen or hallway 1 m. Existing hard full-wall exposure and living front ≥4 m or full wall, garage full front plus side, veranda full front plus conditional side, front setbacks (garage/veranda 3 m, living without veranda 1 m), kitchen rear half, dining exposure 2 m, bath front setback 2 m are historical indicators. V3 retains minimum frontage and appropriate approach/privacy, not mandatory full side/orientation for every shape. Bathroom front prohibition is a conservative project policy; future policies may demonstrate privacy by other measures. EX-03 becomes mandatory only if rear access is explicitly required. Window provision is evaluated separately as installed opening quality, not merely exposure.

### E. Opening validity and functional opening quality (newly included)

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| OP-01 | H | Unique opening IDs, supported types/purposes, correct owner count; interior door/passage joins two distinct actual rooms; exterior door/window corresponds to real exterior wall/owner. An explicitly modeled covered veranda interface may be permitted for entrance/windows; it must represent exterior access/daylight rather than an ordinary internal wall. | Opening ID, type/purpose, owners, wall match. |
| OP-02 | H | Every opening is positive length, lies completely along a single qualifying continuous wall span, does not cross a corner or exceed wall extents, and matches actual connected rooms. | Actual vs matched span, unsupported part and endpoints. |
| OP-03 | H | Opening width satisfies minimum or permitted range by type/use, with minimum corner/end clearances. | Width, end clearances, wall span, limits. |
| OP-04 | H | Openings do not overlap; required spacing between relevant openings is respected. | Opening pair, overlap or clearance deficit. |
| OP-05 | H | Internal opening types respect functional/privacy compatibility. Attached bath only connects to its associated bedroom (no exterior or public pass-through); private rooms and bathrooms require closable doors instead of permanently open passages to public circulation. | Type/purpose, connected types/rooms, prohibited relationship. |
| OP-06 | H | A designated main pedestrian entrance provides actual exterior-to-interior access. If veranda is the entry interface, verify its reachability from outside and connection to dwelling. Other doors claimed as entrances must be accessible and valid. Windows never establish a circulation edge. | Entrance ID, exterior interface, graph witness or unreachable region. |
| OP-07 | H | Any explicitly required secondary/service/vehicle entry or window exists and is valid. | Required opening role, missing or invalid IDs. |
| OP-08 | Q | Prefer sufficient natural-light/air-exchange opportunity via valid exterior windows or allowed veranda-facing windows. | Window count, total horizontal width, available exterior span, rooms lacking windows; proxy only, not lighting or ACH simulation. |
| OP-09 | Q | Prefer sensible door positioning with useful continuous remaining wall area and corner clearance. Bathroom entrances may favor privacy and centered placement where appropriate. | Remaining wall spans and clearances. |
| OP-10 | Q | Avoid needless duplicate passages/doors, excessive door counts and excessive fragmented openings. Multiple openings are acceptable where they serve distinct functional routes. | Per-room and per-wall counts, close/duplicate opening pairs. |
| OP-11 | Q | Prefer appropriate larger cased passages among communal spaces and functional hallway interfaces, without forcing specific pairings or per-wall count. | Connection type/span and relationship quality. |
| OP-12 | Q | Prefer usable, easily located main entrance toward approach and optional service entrance toward kitchen/rear when suitable. | Access frontage, orientation, service route; no forced secondary entrance. |

Opening widths/end clearance: propose normal interior doors minimum 0.8 m, main entry 1.2 m, secondary entry 0.8 m, cased passages 0.9–2.5 m initial policy range (upper can be relaxed for open-plan cases); minimum end clearance 0.1 m normal doors/main/secondary, cased passage 0 allowed where boundary policy permits, preferred 0.1 m. Existing standard shared-wall min 1 m, main entrance 1.4 m, cased 0.9 m follow from span and clearances; do not require another fixed wall length when already implied. Existing windows: standard 0.8 m, bathrooms 0.5 m, minimum end clearance 0.1 m, preferred 0.5 m (bath 0.2 m); window-to-other-opening spacing default 0.5 m historically, with grouped-window exemption (non-overlap always). Retain dimensions as starting configurable policy; use minimum practical dimension rather than exact generated width unless trusted specs require exact. Adjacent grouped windows or appropriate wide glazing should not be rejected just for count/placement. No reliance on exact corner ranking or door swing/furniture/structural lintel model.

Historical window targets/max counts (not universal hard limits): bedroom/living 2/4, kitchen/dining 2/3, hallway 2/2, common/attached bath 1/1. Hallway exposure threshold 5 m before optional window in existing generator; not a V3 hard rule. Existing garage excluded from required-room interior access policy, but V3 checks that requested garage has functional vehicle access and optionally a safe pedestrian route per specification. A garage without interior door can remain viable. Existing generator permitted only specified room-pair types; V3 uses outcomes and a limited semantic privacy restriction rather than wholesale whitelist. Opening caps from source: bed 2, bath/attached 1, living/hall 12, kitchen 3, veranda/garage 1; normal connections bed/kitchen/bath/attached 1; dining per-wall 1 and duplicate pair restrictions with per-wall cased exceptions. Preserve as quality cues, not universal caps. Grouping windows on one wall and cardinal side priority are placement heuristics, not mandatory architectural rules.

### F. Circulation, privacy and relationships

Derive a traversable graph from valid door/entrance/passage intervals, never from window edges or geometric room adjacency alone. For geometry-level distance and clearance, a graph of rooms alone is insufficient. Search feasible continuous routes inside permitted room interiors via valid passage intervals with adequate path width; make route distance and endpoint definitions explicit, and distinguish an actual witness from a bound or approximation. Basic 2D model does not prove full building accessibility. For each required source, evaluate every required target (or nearest among eligible targets when rule says so). Never silently skip a required destination. Global reachability may be checked before clearance-aware route search; a topological path does not prove distance/width.

| ID | Class | Criterion | Evidence / measurement |
|---|---|---|---|
| CI-01 | H | All required interior functional rooms are reachable from the main entrance through actual traversable openings with sufficient width and continuous usable route geometry. | Unreachable room, cut/blocked opening or bottleneck; route witness if needed. |
| CI-02 | H | Shared communal and service rooms have routes from entrance/living without needing to traverse a third-party bedroom, attached bath, or common bathroom as an intermediate space; attached bathroom is accessed through associated bedroom. | Source/target, allowed/prohibited intermediate IDs, failure witness or qualifying path. |
| CI-03 | H | A common bathroom is accessible from communal circulation without crossing a bedroom; each bedroom without its own usable ensuite can reach at least one common bathroom without crossing another private room. | Per source/target availability, route/blocked steps. |
| CI-04 | H | Kitchen and dining (if present) have a usable connection; a trusted maximum walking distance can be enforced when required. No particular hallway count/direct adjacency required. | Path, length, limit, missing connection. |
| CI-05 | H | Passage/corridor width is adequate along required routes, including bends and branching. | Minimum clearance, bottleneck geometry, blocked targets; reuse DM-04 measurements rather than duplicating violation. |
| CI-06 | Q | Important routine routes are short and direct; penalize avoidable detours. | Route length, straight-line reference distance, detour, preferred/zero thresholds. |
| CI-07 | Q | Circulation spaces serve meaningful destinations and limit wasteful dead ends, loops/parallel duplications or inefficient excess area. Loops may be useful; no automatic ban. | Served rooms and route utilization, dead-end regions, unnecessary travel. |
| CI-08 | Q | Reduce interference of through-traffic with privacy and other functional uses; prefer circulation through hallways/shared communal routes. | Intermediate rooms, weighted through-traffic and optional alternative route comparison. |
| RE-01 | Q | Kitchen–dining and living–dining relationships are close in practical distance, without prescribing adjacency. | Nearest boundaries and/or route length, configured threshold. |
| RE-02 | Q | Communal functions and bedrooms are sensibly clustered; unrelated rooms should not unnecessarily interrupt their functional zone. | Cluster extent, intervening rooms, functional-group distance. |
| RE-03 | Q | Prefer convenient veranda–living and garage–interior/service connections when applicable; avoid garage or bathroom opening into spaces where it causes privacy/use issues. | Access route, relationship type, distance, applicable use policy. |

Hard privacy considers existence of at least one compliant route, not merely that shortest unrestricted path is acceptable. If a prohibited direct connection exists (e.g. ensuite opens directly into hallway), OP-05 rejects even if alternative lawful route also exists. For other privacy issues distinguish an unavoidable forced transit route from optional alternative routes and use quality findings for optional interference. Avoid assuming all traffic follows one path; deterministic bounded search, report unknown/blocked if not established.

Existing traffic route preferred/zero values (m): living→bedroom 8/16, bedroom↔bedroom 8/16, bedroom→kitchen 10/20, bedroom→common bath 5/10 (ensuite exemption), kitchen→dining 5/10, living→dining 5/10, veranda→living 6/15, veranda→kitchen 10/20. Other important communal→common bathroom route newly explicit; start with configured 5/10 as provisional quality threshold, not a regulatory requirement. Preferred detour 1.3, zero 2.5; old walking clearance parameter 0.3 m is a search margin, **not** a valid clear corridor width. Define actual clearance separately. Old hard kitchen–dining via one hall 4 m becomes a preference or trusted maximum (quality 5/10 baseline). Old near-boundary proximity for kitchen/living→dining 1/7.5 m; cluster communal 7.5/15 m, bedrooms 6.5/13 m; scaling references 10 m span, min/max scale 0.8/1.6. Avoid scoring both proximity and route distance twice for same outcome; use geometric proximity only as a distinct grouping/relationship signal. Historical candidate circulation proximity thresholds are listed in traceability; do not carry preliminary circles into final polygon measurement.

### G. Deferred concerns

| ID | Deferred | Reason |
|---|---|---|
| DF-01 | Natural ventilation network, mean/worst-direction ACH, reliability, wind simulation | Windows/exposure only give a proxy. Actual airflow requires richer physics and inputs. |
| DF-02 | Full physical wall dimensions, structural viability, opening heights/sills, swing/furniture, building-code accessibility, services, fire egress, daylight simulation | Not established by nominal 2D polygons; no claims about them. |
| DF-03 | Land creation, statutory setbacks and road access feasibility beyond supplied trusted envelope/approach model | Upstream preparation, not candidate generation/evaluation in V3. |
| DF-04 | AI integration, UI, experiment number, final scoring/weights and exact wire schema | Separate subsequent design decisions. |

## 4. Evaluation framework architecture

Proposed internal ownership, not an approved folder tree:

- `domain/`: immutable candidate/specification/configuration-independent shared types, identifiers, geometry and opening semantics, findings/results. No UI or generator imports.
- `contracts/` (or within domain): public input/result contracts, versioned schema and validation. External serialization/parsing separate from computational types.
- `spatial/`: reusable geometry functions plus derived immutable analysis (polygon validity/containment/intersections, actual room area/width/usable regions, footprint/voids/recesses, directional exposure, shared wall topology, opening-to-wall matching and clearance-aware route building). Keep unrelated general helpers small; avoid a miscellaneous utils dumping ground.
- `evaluators/`: domain-focused independent modules following shared interface. Own rule IDs, applicability, measurements, findings and local scoring criteria; no hidden weight or ordering logic. Split only when actual responsibilities warrant it.
- `configuration/`: trusted rule policies, thresholds, tolerance, profiles, schema/version validation. Per-run immutable snapshot of selected configuration.
- `engine/`: deterministic orchestration; registry of evaluator metadata/required analyses, validation gating, result aggregation; bounded computations and explicit error/blocked reporting. Build shared analysis once or cache lazily per candidate where useful. No modification of candidate, no CP-SAT required.
- `reporting/`: project full typed result into compact or detailed representations, no re-evaluation or AI-specific policy. Consumers choose detail level; mandatory failures must not be silently truncated (return counts and explicit truncation/continuation). No UI imports.
- `tests/`: domain geometry and boundary cases, evaluator-specific tests, complete candidate examples, contract and integration tests once implementation is approved.

The independent package name and precise folder placement are deferred. Keep computational features within V3, not in shared Lab foundation. Match the existing feature-based style (public API, contracts/config, implementation, validation, focused checks), not necessarily its exact directory names. Avoid copying Core source or speculative abstractions. Utility functions own facts, evaluators own judgments; do not create multiple inconsistent implementations of overlap, exposure, paths or width.

### Execution and dependency flow

1. Receive candidate and trusted evaluation specification/profile.
2. Validate contract, normalize equivalent representation, validate geometric facts. Preserve submitted identity and candidate/spec revision fingerprints.
3. Derive valid common spatial analysis; identify unavailable facts.
4. Execute applicable domain evaluations with declared analysis requirements. Independent evaluators may run despite unrelated failure; dependent results become BLOCKED with reason rather than fabricated scores.
5. Aggregate validity (all mandatory applicable rules proven; required blocked/error means not established) and quality separately using central normalization. All quality evaluators use documented local bounded scale or explicitly declared measurement range; exact scale and weights later. No compensation for mandatory failure. Not-applicable items excluded transparently, not counted as perfect; disclose partial coverage and weights if applicable.
6. Return typed result. Read-only detailed diagnostics available; no candidate change or recommendation that assumes generator mechanism.

Each evaluator receives a consistent context: candidate, trusted spec, policy for its own domain, read-only derived analysis. Each returns evaluator ID/version, execution status, per-rule outcome, optional local quality score and findings. Findings have stable rule ID, severity/class, affected room/opening IDs or geometry references, measured actual/required and units, concise message, and optional small evidence/witness. For route failures name the unreachable source/target and relevant blocked transitions; for overlap identify both rooms, area and region. No need to send geometry for successful checks by default. Full result can be used for human/automated inspection; any future AI adapter only consumes these public contracts, not internal modules.

## 5. Source traceability and disposition ledger

Reference source paths below are relative to the baseline repository root. Main packaged Core defaults and Lab V2 differ. This ledger maps prior families, not a line-by-line source copy; classifications in section 3 are proposals, and historical configuration values do not automatically become V3 defaults.

| Source / previous rule | Disposition in V3 |
|---|---|
| `src/fpg_core/floor_plan_preprocessing/{business_rules,validation,normalization,preparation,sizing,coverage}.py`: inventory, mandatory types, stable IDs, size category/width/area, floor bounds/area feasibility | CT-01, IN-01/02/03, DM-01/02/03/04, UT-01, SI-01. Reject missing required inventory; do not auto-create halls or force majority size when individual specs are trusted. |
| Preprocessing floor rectangle selection, aspect 0.5–2, preferred ratios and residual 20u, buffer 500/1000 u², grid spacing 10 | Upstream generation heuristics removed as mandatory. Retain explicit user area/dimensions/shape limits when provided (UT-01). Coverage 80% of selected rectangle not automatically used. |
| `src/fpg_core/buildable_land/{validation,setbacks,pipeline}.py`, `usable_land/{search,pipeline}.py` | Trusted boundary contract and GE-02; DF-03 for land validation, setbacks, road-based rectangle search. Do not let candidate move boundary. |
| `floor_plan_solver/model.py`, preparation/inventory: present rooms, bounds, no overlap, area size, coordinate grid, optional hall count | IN, GE, DM, UT. Drop integer solver grid, optional placeholders, seed-bound movement and hallway count as architectural constraints. |
| `constraints/h_aspect_ratio.py`, special garage/veranda dims and orientation | DM-02/03/04, SH-01. Generalize actual usable geometry; rectangular 0.6–1.8, garage 0.45–0.7, veranda 1.2–3.5 are historical proportion references, not hard bbox limits. |
| `h_room_relations.py`, attached bathroom pairing, `h_circulation_relationships.py` and preprocessed room relations | IN-03, OP-05/06, CI-01/02/03/04, RE-01/03. Generalize direct/hall adjacency and one-intermediate patterns to actual compliant paths. No forced index-based pairing unless explicit trusted association. |
| `h_hallway_connectivity.py`, `h_hallway_dimensions.py`, `h_hallway_shared_wall.py`, `h_hallway_parallel_overlap.py`, `h_bathroom_hallway_shared_wall.py` (room_specific) | DM-04, CI-05/07/08, UT-02, SH-02. Drop prescribed hall partitioning/max shared wall 2m/parallel overlap caps 4/3m/max half building span/maximum one primary bathroom hallway side plus 1m as mandatory. Evaluate actual usability, efficient space and privacy. |
| `h_minimum_coverage.py` | UT-01 conditional trusted target. P03A injects effective .8 in pipeline; raw solver settings zero. Don't reuse denominator. |
| `exposure_rules.py`, `h_front_wall_setback.py`, `h_front_facing.py`, registered `h_boundary_placement.py`, `h_fully_shared_wall.py` | EX-01/02/03, PL-01/02/03, FP-03/05, RE. Preserve privacy/usable frontage/approach/compactness without forcing all full walls or sides. |
| `h_room_zoning.py`, `s_room_center_line.py`, `s_floor_cluster_position.py`, `s_room_orientation.py`, `s_bathroom_depth.py` | PL-01/02/03, RE-02. Drop hard 3×3 zones, exact centerline and absolute front-position biases; evaluate relative placement. Centerline/cluster multipliers zero in defaults. |
| `s_room_size_relations.py`, `s_room_relations.py` | SI-02/03, RE-01/02/03. Merge repeated reciprocal rules and preserve optional kitchen–dining/bedroom clustering. |
| `s_dead_space.py`, `s_hallway_efficiency.py`, soft shared-wall coverage | FP-03/04/05, UT-02, CI-07. No rectangle bounding-area fill, fixed shared-side counts or exposed perimeter alone as obligation. |
| `s_seed_stability.py` | Removed: previous iteration movement is producer mechanics, not a final-output architectural property. |
| `src/fpg_core/candidate_scoring/evaluators/{zone_suitability,exterior_clearance,circulation_quality,functional_group_purity,spatial_distribution,spatial_occupancy}.py` | PL, EX, CI, RE, GE, FP. Preliminary point/circle approximations, nearest-neighbor anti-clumping and zone map replaced by actual polygons and functional clustering. Spatial distribution disabled by default. Historical boundary proximity preferred/zero m: ensuite-bed .2/2, living-veranda 0/3, dining-kitchen .5/3, kitchen-living 1/5, dining-living .5/3.5, bath-bed 1/5, bed-living 1/6, bath-living 1/5, garage-kitchen 1.5/6, garage-living .5/4, garage-veranda .5/3. These remain references, not duplicate quality penalties. |
| `floor_plan_post_processing/processors/{remove_placeholders,grid_snap,rectilinear_simplification}.py` and validation | IN-02, GE-01–03, CT-01. Remove transformations; no silent snap; representational simplification only. |
| `processors/{wall_extension,extension_quality,exterior_boundary_regularization}.py`, `protection.py` | FP-01–05, SH-01–04, DM-01–04, GE, CI. Retain defects and preserved architectural properties; drop repair search budgets, room-growth relative to seed, max extension count/distance, original wall correspondence and expansion flexibility as final validity rules. Historical partial-extension depth/width .75, contact fraction .2, central depth .15, area growth .35 and size excess .1 are diagnostic clues, not independent hard limits. |
| `processors/{veranda_expansion,hallway_merge}.py` | DM-04, SH, CI, UT. Width/usability/connection and nonfragmented circulation; no mandated expansion/merge, count, or identity redirects. |
| `floor_plan_scoring/evaluators/{geometry_integrity,enclosed_voids,inward_recess,room_placement}.py` | GE, FP-01/02, EX, PL; critical exposure/geometry/recess intent retained, threshold conflicts recorded in domain sections. |
| `floor_plan_scoring/evaluators/{architectural,bedroom_quality,room_size_consistency,living_room_balance,room_relationship_quality,private_zone_quality,floor_traffic_quality}.py` | FP, DM/SI, UT, RE, CI. Keep core measurements; merge wrappers/older evaluators, no double weighting. Existing route evaluator can skip targets with no eligible pair; V3 explicitly fails missing required targets. Original scoring depends on actual openings. |
| `floor_plan_scoring/evaluators/natural_ventilation.py` | DF-01, OP-08/EX-01 proxy only. |
| `floor_plan_openings/validation.py`, `constraints/shared.py`, `features/{interior_doors,exterior_doors,windows}.py`, `config.py`, `docs/reference/floor_plan_openings.md` | OP-01–12, CI-01–05, IN-03. Preserve wall-match, cardinality/type/purpose, width, clearances, spacing, reachability, privacy; relax exact width/count/side/pair whitelist, duplicate and same-wall window restrictions to meaningful policy/quality. No opening generation or solver objectives. |
| `src/fpg_core/generation_defaults.toml` plus Lab V2 snapshot `fpg-lab/workspaces/v2/core/fpg_core/generation_defaults.toml` | Numerical reference used throughout. Differences: main shared-side preference bed/dining/hall/veranda 2/2/2/1 vs Lab 3/3/4/2; Lab initial dining/hall front-centre allowed unlike main; Lab soft bedroom–bedroom and veranda–garage adjacency; main hard veranda–living relation. These are reconciled via FP/CI/RE, not copied as competing rules. |
| `fpg-lab/workspaces/v2/experiments/p_series/p03a/{configuration,pipeline,preprocessing,sizing}.py` | Effective sizing version 3, opening policy version 4, evaluation version 5, policy coverage injection, actual-opening final score. Profile migration and saved overrides not copied. |
| Existing scoring manager/config | Central registry/typed results, critical validity versus weighted quality inspiration. Historical functional weights (exterior 17, size 17, ventilation 15, traffic 12.75, placement 12.75, relationship 8.5, privacy 8.5, living 8.5) deliberately not adopted. Keep normalization central, applicability explicit. |

## 6. Workspace integration boundary (later)

As of the reference commit, Lab discovers `workspaces/*/workspace.toml` and `experiments/*/*/experiment.toml`; workspace IDs match lowercase directory names. Existing development guide describes workspace-specific `core/fpg_core` snapshot and launcher Core-source verification. V3 deliberately has no such runtime dependency. Later inspect CLI/bootstrap/lifecycle/worker and introduce the smallest explicit supported Core-independent workspace mode. Do not stub a fake Core or import stable Core by accident. Keep shared dashboard/foundation generic, existing V1/V2 behavior unchanged. Existing canvas is reused via a workspace-local adapter where compatible; UI rendering must not alter evaluated geometry. No workspace/experiment manifest is added now because this is documentation-only, not a registered runnable workspace. Experiment ID after reviewing catalogue conventions.

## 7. Later design sequence and acceptance examples

1. Review this catalog; finalize hard vs quality and specific policy values (especially privacy/exposure, windows, minimum dimensions and intentional outdoor areas).
2. Design stable data and trusted requirement contracts, shared geometry semantics and failure/report types; define numerical tolerance, route endpoints, width and recess measurement, deterministic analysis and resource bounds.
3. Design modular registry/orchestration/reporting and initial implementation sequence; select appropriate geometry tools only after inspection/authorization. No need for CP-SAT unless a bounded verification subproblem demonstrably benefits.
4. Implement independent V3 framework and focused tests in later approved phases; then Lab UI and experiment registration; AI integration only after that foundation.
5. Test candidate variety, not just samples reverse-engineered from the old solver.

Essential acceptance cases for later tests:
- Rectangle and unconventional valid L-shaped/branched designs both accepted; room and hallway geometry checked genuinely.
- Same room inventory, different valid spatial arrangements; no mandatory hallway where direct circulation suffices.
- Required room missing, wrong ID/type, overlapping or out-of-envelope regions, self-intersection; report exact violations; never repair.
- Narrow L-shaped neck or deep protrusion that area/bbox alone would miss; report location/deficit.
- Enclosed pocket, deep narrow/nested recess versus wide shallow intentional offset; correct classification.
- Two rooms touching but no door: unreachable; fake door/wrong owners/off-wall/opening overlap: fail; window never creates path.
- Valid actual alternate route through public rooms even when shorter route is prohibited; required bathroom inaccessible without bedroom transit fails.
- An open veranda serving entrance plus a separate garage with legitimate outside access; distinguish exterior interface from indoor pass-through.
- Optional absent dining/window/service door handled explicitly; required absent opening fails, not silently skipped.
- Quality cannot mask invalidity; blocked/error not mistaken for pass; deterministic equivalent geometry input order produces equivalent findings.
- Compact and detailed reports share facts/validity and support stable IDs/measurements without requiring all internal analysis on every submission.

## 8. Review status and known limitations

- Prior investigation and targeted opening-source inspection are static source/configuration reviews against the pinned baseline. No pipeline execution or local stored-profile audit; no claim of exhaustive historical experiments or external regulatory verification.
- Rule assignments and new outcome definitions are recommendations under the user's authorization to generalize, not commitments to final thresholds. Particularly review whether front bathroom visibility is a hard rule, what counts as an intentional outdoor void, which windows are required, and usable-width/area definitions. The initial proposed minimum clearances/widths are inherited starting points, not certified standards.
- Confidence in specific geometric algorithms and thresholds requires later experiments. A route or width computation must establish the intended property and report unverified when it cannot; a high score alone does not establish building safety.
- No source implementation, Core, existing experiment configuration, manifests, AI integration, or UI has been changed. This note is stored in the requested temporary planning directory (requested spelling `tempory-planning-notes`).
