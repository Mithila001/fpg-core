# V3 / T-04-A — configuration architecture and policy consolidation

Status: planning only. Companion [04-proposed-policy.default.toml](04-proposed-policy.default.toml) is a parseable TOML draft for review, **not** an active experiment configuration. No evaluator implementation, workspace manifest, launcher changes, settings migration or runtime behavior is introduced here. The draft is the initial numerical policy design for the independent evaluator described in [01](01-consolidated-evaluation-specification.md), [02](02-domain-architecture-and-data-contracts.md) and [03](03-evaluation-framework-architecture.md). Those notes define the rule catalog, domain model and formulas; this note resolves ownership, schema, inherited values and remaining configuration decisions. Baseline reviewed: branch v3 at f0ecd0901365f79ce0073e6d237e4642ae8188c2.

## 1. Principles and scope

- One independent, readable default TOML policy for the experiment. No runtime dependency on Core or V2 and no reuse of their configuration classes or solver settings.
- Separate authority over (a) floor-plan requirements, (b) evaluator policy, (c) the candidate, and (d) host execution limits and preferences. The producer cannot override policy or requirements.
- Retain prior research where its **architectural meaning** remains sound. Numerical similarity alone is not a reason to copy a generation restriction. In particular, nothing implies that a floor plan must use the whole buildable envelope, have a rectangular perimeter, contain hallways, have a fixed topology or use prescribed room positions.
- Keep fundamental correctness and assurance in code. TOML supplies domain parameters and quality priorities, not executable expressions, arbitrary rule definitions, CP-SAT configuration or validation bypasses.
- All required hard room sizes, opening clearance, exposure and eligible path semantics are evaluated against the same immutable resolved policy. Score weights cannot change mandatory outcomes. Unknown requirements or unsupported analyses cannot silently become satisfied.
- Use project units everywhere in policy: 10 project units = 1 metre; 100 project units squared = 1 m². A value of 20 in a length field means 2 m, and 1100 in an area field means 11 m². Ratios are unitless fractions unless named otherwise. Scores are 0–100. Weights are non-negative relative quantities, not percentages required to sum 100.

## 2. Source verification and disposition

### Verified P-03-A source of truth

Paths relative to repository root at the reviewed commit:

| Source | Observed behavior |
|---|---|
| fpg-lab/workspaces/v2/experiments/p_series/p03a/configuration.default.toml | Only three overrides: opening_generation_version = 4, room_sizing_version = 3, evaluation_version = 5. Not the complete architectural configuration. |
| .../p03a/configuration.py, default_profile() | Calls V2 Core default_generation_document(), renames generation_policy to ma2, then merges the experiment bundled or layered override. Older upgrades are migration logic, not new V3 requirements. |
| fpg-lab/workspaces/v2/core/fpg_core/generation_defaults.py and generation_defaults.toml | Actual bundled schema 9 policy, 10 units/m, preprocessing, solver constraint settings, post-processing, scoring, opening-generation policy and room sizing. |
| .../p03a/sizing.py and pipeline.py | Compile sizing back into the existing Core preprocessing and solver schema and validate it through CoreConfigCodec; derived fields stripped from editable profile. V3 does not need that bridge or duplicate derived sizing fields. |
| .../p03a/presets.py and requirements.default.toml / requirements.average.toml | Single house size assigned to all requested rooms; bundled requests medium, max_width=220, max_length=165, aspect_ratio=4:3. V3 adopts explicit per-room override capability, removes aspect ratio and converts the dimensions to the permitted envelope. |
| .../p03a/config/state.toml | Bundled saved/draft UI state, e.g. Full 140×160 and Average 220×165, plus refinements, hallway count and solver preferences. These are not the shipped requirements defaults or policy authority. No personal state is copied. Ignored local profiles are unavailable via branch files and not presumed current. |
| fpg-lab/config/README.md and fpg-lab/src/fpg_lab/foundation/configuration.py | Lab's named-table settings layers, recursive mapping merge, scalar/list replacement, TOML read/write, null marker and local state import. Reuse the host ownership/layering pattern, not Core migrations. |

The main branch was inspected as a branch reference; v3 is the explicitly requested active design branch and includes the prior three notes. Source of values is the V2 snapshot used by P-03-A, not a guessed main/latest profile or another repository.

### Import ledger

| Source family | Retained in V3 policy | Deliberately excluded or reinterpreted |
|---|---|---|
| preprocessing.room_count_rules | Same baseline residential inventory minima/maxima except hallways; exact requested room IDs authoritative | hallway 1–10 / mandatory minimum; aspect-ratio choices, required-area buffer 500, floor-area buffer 1000, candidate search spacing and floor rectangle search |
| generation_policy.room_sizing | All 24 small/medium/large min/max area bands; 6 ordinary room min widths; garage min width and length; veranda min depth; 10-unit hall width | calculated max_width from area and aspect ratio; old 0.6–1.8 aspect or veranda 1.2–3.5 hard bands; hallway 12-unit max width, 120 area and per-category 20/30/50 max segment lengths; generated capacity normalization |
| floor_plan_solver hard/soft constraints | Meaningful exposure, privacy, pairing, relative size, functional route and area ideas retained through outcome rules | fixed zone prohibitions, room adjacency whitelist/overlap 10, bathroom-hallway shared sides, fixed center lines, limited hallway spans, solver stages/weights, rectangle-specific conditions, exact hallway counts, hidden minimum building coverage |
| final scorer critical gates | Explicit hard geometry, voids, inward recess (10,1.0,1), qualifying exterior spans (20,20,10) | critical minimum score 100 and critical-gates-only mode; rear exposure as a universal hard condition becomes quality unless explicitly required |
| final scorer functional | Ratio bands and spread, footprint measures, utilization, path distances, detour and privacy penalties, clustering and room placement thresholds | old group allocations, scaling by house extent, heatmap cell size, reference generation geometry, double weighting, ventilation simulation |
| generation_policy.opening_generation | Min practical widths and end clearances, spacing, window width targets, passage range, optional rear entry preference | placement priorities, full pair whitelist, duplicate cap constraints, exact corner rankings, generated window count caps, placement solver/feature switches and optimization config |
| post_processing processors | Architectural issue definitions from note 01; recess/sliver/void/perimeter checks and shape cleanliness | merge, expansion, smoothing, wall extension, repair limits as actions; never fix candidate and never silently grant postprocess oversize allowance |
| preset documents | Full/Average room list, default medium, rectangle dimensions as buildable input | original aspect ratio, saved state draft values, automatic hall count, generator options |
| natural_ventilation | Opening/exposure opportunities only | ACH/wind physics, heatmap and other quantities not established by nominal 2D layout |

## 3. Configuration authority and storage

Four separate contracts, with explicit boundaries:

| Document | Owner | Examples |
|---|---|---|
| Requirements / trusted request | user or trusted host | buildable polygon (or rectangle shorthand), front, required room IDs/types, house size/per-room override, optional area caps, specific entrance/window/association requirements |
| Evaluation policy | trusted evaluator operator | size templates, inventory policy, mandatory limit values, numeric contract, quality weights/thresholds |
| Candidate | producer | room polygons, opening segments with IDs/kind/role/owners, optional requested association subject to validation. No policy, score, tolerances, target data or cached measurements. |
| Execution/presentation options | trusted host | resource budgets, diagnostic level, result retention, display properties. Never domain preferences or ways to ignore violations. |

Recommended implementation destination **later**:

    fpg-lab/workspaces/v3/experiments/t_series/t04a/
      configuration.default.toml   # reviewed copy of design draft when implemented
      requirements.default.toml    # Full preset
      requirements.average.toml    # Average preset
      experiment.toml              # future registration only

    fpg-lab/workspaces/v3/infrastructure/evaluation/configuration/
      policy.py                    # immutable validated typed policy
      loader.py                    # parse and resolve (no Lab imports required)
      validation.py                # cross-field consistency, registry checks

No need to split a small policy across many runtime files. The Lab adapter can use existing experiment_settings pattern: workspace local defaults, optional series defaults, bundled file, experiment-local override, explicit authorized caller overrides, in that observed order (later layers win). A full explicit profile is a separate complete document, not implicitly merged into unknown defaults; choose one loader mode and record it. The evaluator library itself receives resolved immutable policy, not paths nor UI/editor state. Only the Lab/host decides which local override files to use. No automatic legacy V2 import, no hidden environment variable overrides of rules, no SQLite profile coupling, no copying user data. If layering uses the generic Lab helper, strict-decode each partial layer in policy-aware mode: unknown fields or invalid types must not be masked by a later layer. Validate complete required settings and cross-field consistency after merge. Mappings merge by key; scalars and lists replace; optional removal via explicit host operation or complete replacement, not magic null markers. Do not adopt Lab's reserved __fpg_null__ marker for this independent v1 policy; absent optional field means absent; if generic read_config converts null markers, reject them at V3 boundary for fields not explicitly nullable. No nulls needed in initial TOML.

Run setup loads policy, resolves trusted requirements against that policy, binds candidate, computes. Changes to policy/requirements invalidate previous result in UI; never silently relabel a previous score as current. Capture normalized resolved policy and requirement snapshots, fingerprints and evaluation algorithm revision. Canonical fingerprint uses sorted mappings, deterministic serialization of normalized values and schema version; config whitespace/comment edits do not change semantic hash. Audit sources/layers separately (not part of semantic equality). A new run sees new config; a running evaluation does not see live edits. Reproducibility also requires numeric model, runtime limits and algorithm revision. Record timing separately.

## 4. Policy schema and settings ownership

The companion TOML enumerates proposed defaults for every quality rule, the complete room-size table and relevant mandatory threshold families. Keys are illustrative of a stable schema to implement; parseable draft does not establish implementation completeness. Use typed settings with a registry-linked rule ID and semantic validation. No dynamic evaluation of expressions. Avoid two keys specifying the same limit.

| Section | Responsible concern | Semantics |
|---|---|---|
| schema_version, profile_id, project_units_per_meter | config loader/contract | v1 schema, named residential profile; units must be exactly 10 in v1, not an adjustable scaling knob |
| numeric | domain/analysis | exact input coordinate precision; uncertainty bands for derived calculations only |
| inventory | IN-01/03 | site-specific residential profile counts for supported nonhall types, allowed auxiliary hallway type, max ensuites per bedroom |
| room_sizes | DM-01/02/03/04 | room-specific usable dimension minima, small/medium/large area bounds; no hall size band |
| rules.inward_recess | FP-02 | functional width, depth/width, nesting |
| rules.exterior_exposure | EX-01/02 | min exterior spans, front exposure prohibition policy |
| rules.circulation | CI-01–05, DM-04 | clearance parameters and privacy categories; mandatory obligation structure in code |
| openings | OP-01–07, DM-03 | kind/role-specific widths/ranges and spacing; selected semantic policy. No placement logic. |
| scoring.weights | engine | relative global quality-domain allocation |
| scoring.rules."<rule-id>" | rule registry and aggregation | enabled, relative local weight, typed score thresholds and subfamily weights |
| optional preferred area bands under room_sizes.<type>.<size> | SI-01 | only explicit desired range inside hard area bounds; absent by default |
| optional requirement limits, specific openings, area goal | trusted request | not global policy or candidate fields; omit when not specified |

All CT/IN/GE/DM/FP/UT/EX/OP/CI hard rule IDs remain in the registry, even where no settings are required. No generic hard rule enable/disable switch. Required exact identities, supported topology, containment, nonoverlap, absence of unallocated enclosed void in v1 (no labeled-void model), unique valid opening ownership, actual portals, privacy/ensuite owner-only access, required common bathroom access and proof semantics remain code invariants. Some mandatory numeric thresholds may be tuned by a trusted operator while remaining meaningful and finite; a future alternative residential policy is a deliberate versioned profile, not a hidden way to bypass the default. Where an enum list encodes baseline mandatory categories (front-prohibited bath types, private intermediate or closable-interface types), validate the mandated baseline members; extension allowed only for supported types whose semantics are defined. No arbitrary deletion in the v1 residential profile. Auxiliary room types restricted to hallway until more are explicitly supported. Inventory max_ensuites_per_bedroom=1 initial policy (greater than one not yet supported by contract).

### 4.1 Inventory and size templates

Baseline count ranges from V2 preprocessing: bedroom 1–5, common bathroom 1–3, ensuite 0–5 (also at most number of bedrooms), living and kitchen exactly 1 each, dining/veranda/garage 0–1 each. Bounds validate **trusted request**; candidate must match exact requested IDs/type, not merely ranges. No fixed hallway count or maximum architecturally; resource bounds can cap total objects for evaluation without implying architectural failure.

The following values are directly from V2 generation_policy.room_sizing in shipped TOML, expressed in project units (area u²). Unlike old generated rectangles, these limits apply to true polygon area. Minimum dimensions are actual usable dimensions, not the bounding box. The prior note's statement that old small bath raw area 200 was compiled to 225 is historical; current shipped V2 document already contains 225.

| Type | Usable dimension (u) | Small area | Medium area | Large area |
|---|---:|---:|---:|---:|
| bedroom | 25 | 850–1100 | 1100–1500 | 1500–2000 |
| living_room | 25 | 950–1400 | 1400–2200 | 2200–3200 |
| dining_room | 25 | 850–1100 | 1100–1500 | 1500–2000 |
| kitchen | 18 | 550–800 | 800–1200 | 1200–1800 |
| bathroom | 15 | 225–350 | 350–550 | 550–800 |
| attached_bathroom | 15 | 225–300 | 300–450 | 450–650 |
| garage | width 24, length 48 | 1152–1600 | 1600–2000 | 2000–2600 |
| veranda | depth 15 | 300–500 | 500–900 | 900–1400 |
| hallway | clear width 10 along required routes | n/a | n/a | n/a |

Default minimum dimension specified once per type; optional size-specific overrides can be added later only if useful. Resolve effective size from trusted room.size or house size (required); never choose a smaller/larger category after seeing candidate. All min_area/max_area are hard bounds under note 02. A medium bedroom 1500u² passes its range at equality, 1530 fails even if valid in large category. No maximum width inherited from derived rectangle math. Both area bands and minimum usable region must be checked; area alone cannot make a thin unreadable strip valid. Rectilinear L shapes allowed. Garage needs 24×48 usable region and exterior vehicle access; veranda depth policy still requires a precise contiguous-region definition. No generated hallway area or length constraints.

SI-01 distinct desired area band: defaults deliberately absent, because P-03-A size ranges now serve as hard min/max and no trusted preferred target has been supplied. A configured preferred_min_area/preferred_max_area pair must lie within mandatory bounds. Optional trusted per-room preference may narrow or replace a configured preference without weakening hard policy; if outside hard bounds reject. SI-01 becomes N/A where no explicit preferred band exists, weight renormalized only for actual nonapplicability. Proposed zero score factors 0.75/1.25 remain from note 03; zero thresholds may be outside admissible hard range, in which case a valid plan cannot reach zero (not a reason to change mandatory size). Do not silently invent midpoint targets to make SI-01 active.

Necessary feasibility checks on requirements: supported inventory, valid association count, positive envelope area, summed min room areas no greater than envelope area and any applicable occupied-area cap (respect denominator/included types). Medium bundled Full sum of room minima = 3×1100+350+300+1400+800+1100+500+1600 = 9350u²; Average sum = 7950u² (2×1100+350+1400+800+1100+500+1600). Both fit area-wise in 220×165=36300u², but this does not prove layout feasibility. Hall or required clearance/geometry may add constraints. No floor preparation or size normalization.

### 4.2 Mandatory numerical settings

| Setting | Initial | Source and disposition |
|---|---:|---|
| FP-02 recess min_width / max_depth_to_width / max_nesting | 10 / 1 / 1 | final inward_recess gate; actual footprint pocket enumeration still required, no heuristic proof |
| EX-01 bedroom & kitchen span | 20 | final exterior exposure compliance |
| EX-01 common & attached bathroom span | 10 | bathroom threshold inherited; separate explicit same default for ensuite |
| EX-02 no front bath exterior | both bath types | prior hard no-exposure rule, retained baseline; front from requirements |
| CI ordinary pedestrian body | 6 | new proposal adapting old walking clearance radius 3; square orientation/nominal geometry model described in note 03 |
| DM-04/CI-05 hallway clearance | 10 | old min hall width; applies actual usable routes including bends, not bbox; portal transition separate |
| Interior door min width/end clearance | 8 / 1 | P-03-A defaults |
| Main entry min width/end clearance | 12 / 1 | P-03-A defaults |
| Secondary entry min width/end clearance | 8 / 1 | P-03-A defaults; optional unless trusted requirement |
| Cased passage min/max/clearance | 9 / 25 / 0 | old range and clearance, no fixed preferred generated width |
| Vehicle access min width/end clearance | 24 / 0 | new provisional proxy derived from garage usable width; old opening generation did not define this role |
| Ordinary window min width/end clearance | 8 / 1 | old defaults interpreted as minimum not exact fixed placement width |
| Bath/ensuite window min width | 5 | old type override; inherits ordinary clearance 1 |
| Window-related separation | 5 | old window spacing; grouped-window exception only for adjacent window-window, nonoverlap never exempted |

For opening lookup first determine role and kind, then exact matching override. Main entrance role uses main entry limits even if a passage is allowed on exterior/semi-outdoor interface; vehicle access uses vehicle role limits, not generic pedestrian cased max. Ordinary internal passage uses passage range; ordinary internal door uses interior limits. Window kind with daylight only uses window width and applicable type override. Single owner exterior vs two owner connection, and permitted living–open veranda daylight interface per note 02, independently verified. Door vs passage semantics must not create a route from a window or vehicle-only aperture. One designated main pedestrian entry required (additional explicit secondary roles allowed). An interior door requires room-side clearances against matching span; derived minimum shared wall = minimum width + 2×minimum clearance (10 interior,14 main,9 cased), not separately stored. Verify actual continuous span and openings at end/corner by exact segment measures. Opening-spacing rule initial scope: nonoverlap required for all; any pair on same compatible wall involving a window needs spacing unless two windows are grouped, actual adjacency allowed without overlap. No invented door-to-door specific min spacing beyond nonoverlap and wall/end rules.

Garage clearance cannot be zero-width through another unrelated room. Use contiguous 24×48 space and a usable 24-unit aperture connected to exterior, not merely garage adjacency; detailed vehicle path model not turning simulation. Confirm geometry and bound semantics before activating DM-03 as assured; 24/0 is a proposal, not project precedent for an aperture. For accessible main entry from exterior, requirements' supplied buildable envelope and approach orientation are not road/access-path geometry, so verify modeled exterior transition only, not legal ingress or actual site approach.

## 5. Quality settings and scoring controls

The draft implements the parameter schema for all 27 proposed local quality rules (not their algorithms). It preserves the note 03 0–100 raw scores, linear decreasing/increasing/band functions, local domain score and centralized global normalized weights.

| Domain (global relative weight) | Local rules (relative weights) |
|---|---|
| room_shape 12 | SH-01 30, SH-02 30, SH-03 15, SH-04 25 |
| room_sizing 13 | SI-01 40, SI-02 35, SI-03 25 |
| footprint 16 | FP-03 35, FP-04 35, FP-05 30 |
| utilization 9 | UT-02 55, UT-03 45 |
| exposure_placement 12 | EX-03 25, PL-01 30, PL-02 20, PL-03 25 |
| openings 12 | OP-08 35, OP-09 20, OP-10 15, OP-11 15, OP-12 15 |
| circulation 18 | CI-06 50, CI-07 20, CI-08 30 |
| relationships 8 | RE-01 25, RE-02 35, RE-03 40 |

Both levels sum 100 in initial draft for readability, not a validation requirement. If user changes circulation weight to 30, raw scores unchanged; normalized weight becomes 30/(100−18+30)=26.79% when all domains applicable. Individual rule weights similarly normalize within owners. Weights zero affect scoring, not hard validity. Enabled=false excludes a quality check explicitly; only genuine N/A removes applicability automatically. Missing data, unsupported geometry, search limits or errors do not renormalize to an apparently complete score. Validity valid/invalid/undetermined independent; official quality only if valid and all applicable positive allocations measured. No minimum quality score required for mandatory pass. Rules with all local weights zero yield no eligible contribution, report excluded. All global weights zero explicitly validity-only. Zero allocation to one domain does not suppress its mandatory rules.

### 5.1 Provenance of quality thresholds

| Rules | Historical references retained or new choices |
|---|---|
| SH-01/02/03/04 | New generalized shape proxies from note 03: aspect 2→4; branch ratio 1→3 with 50% worst-branch blend; short wall length 10 historical footprint reference adapted to room wall share 0.05→0.25; usable region share 0.55→0.90. Initial SH-01/02/03 ordinary rooms only, SH-04 also garage/veranda; hallway shape judged through actual corridor/utility rather than forcing rectangular or simple straight corridor. |
| SI-01/02/03 | SI-01 opt-in preferred room area band; SI-02 merged ratio intervals from solver plus final scorer. Note actual V2 shipped final scorer default_full_penalty_ratio_delta=1, while underlying evaluator fallback and note 03 used 0.5; draft **intentionally selects 0.5** provisional (stronger preference, never hard). SI-03 spread preferred 0.5 bed/0.6 baths from final scorer, zero 1.0/1.1 proposed with delta 0.5. Use max/min−1 within comparable size group. |
| FP-03/04/05 | Historical preferred/zero excess turns 4/18, reference span100, short step10, significant step1, perimeter ratio1.2/1.8. Note 03 actual-footprint excess turns and pocket share formulas new. Local turn allowance historical 2 not separate score; diagnostics only. FP-05 preferred recess ratio .75 from earlier repair target; full severity at current hard max depth ratio rather than duplicated 1.0; require preferred < max. If legitimate policy has no softer interval, define zero-width behavior or reject configuration, not divide by zero. |
| UT-02/03 | Historical hallway/living .5/1 and living share .12–.35, zero .04/.65. Denominator in note03 indoor living functions and circulation; no garage/veranda. UT-01 envelope coverage informational unless explicit area/coverage constraint. |
| EX-03 / PL-01–03 | Rear span10 inherited; front setbacks old 10/30, provisional zero30/60; kitchen rear fraction .25/.75 adapted from old rear-half idea; bath setback20 and dining span20 retained. Bath/dining family weights equal initial. |
| OP-08–12 | Window width×target count gives 16 ordinary /5 bath, hallway applies at span50; no enforced generated counts. Preferred end clearances 5 ordinary/2 bath window, 1 cased desired; main6 and secondary4 directly from V2 (refines note03's ordinary shorthand); bath/ensuite door minimum equals preferred1 in source, omit that clearance submetric rather than divide by zero. Remaining clear wall share and 70/30 blend new. Redundant share 0/.5 new; wider communal passage8/15, rear service path 50/100, front approach cap50 new. |
| CI-06 | All eight old route families and thresholds retained, plus living→common bath 50/100 new; detour1.3/2.5, distance/detour .8/.2 inherited. Optional non-ensuite bedroom target exemption only if real usable ensuite proven. No dynamic building-span scaling. |
| CI-07/08 | Unserved hallway branch share .05/.35 new; old privacy penalties hallway0/dining15/living30/other35 and veranda100 with explicit approach exception. Actual route search and hard prohibited private intermediates independent. |
| RE-01/02/03 | Historical proximity10/75 and cluster75/150,65/130; new generalized geometry grouping, no old scale .8–1.6. RE-03 provisional proximity numbers from earlier candidate relations (0/30,5/40,15/60,5/35) not mandatory adjacency. |

Route settings in TOML keyed by stable family name, with preferred/zero length and weight; allowed endpoint and pairing semantics remain rule definition code (e.g. all unordered bedroom pairs vs closest eligible bath). No generic graph rule DSL. Changing family threshold modifies preference, not privacy/reachability obligation. No optional config can disable CI-01–05. Similarly SI-02 uses named fixed relation families and typed compared/ref types; validate these match allowed family identities and avoid reciprocal duplicate aliases. Rule subweights (e.g. SH-02 worst branch, CI-06 detour/distance, OP-09 clearance/wall, OP-12 service orientation/main/service, PL-03 bath/dining) are validated nonnegative and normalized among applicable components, except fraction blend parameters in [0,1] where complementary weight is derived. Keep fixed mathematical constants in code instead of exposing every algebraic coefficient, unless meaningful for operator control.

The fixed model of quality rule formulas is note 03. Policy holds numerical thresholds and enabled/weights, not geometry algorithms; thresholds must not be confused with proof criteria. In particular unresolved core, branch, recess and corridor algorithms stay explicitly unavailable until implemented and tested. The draft lists their desired policy so implementation is not forced to invent data. It does not pre-certify results or authorize falling back to heuristics.

## 6. Numeric settings and runtime limits

Proposed numeric input precision: 0.01 project unit = 1 mm, exact decimal tokens aligned to integer ticks. Not a search grid; user may submit coordinates using arbitrary supported precision and arrangement; reject too-fine coordinates rather than snap. Buildable polygon diagonal edges allowed; room polygons rectilinear. For exact predicates on grid use integer/rational comparisons wherever feasible. Derived clipping/offset operations may produce non-grid numbers. Draft distance_uncertainty=1e−6 units and area_uncertainty=1e−6 squared units are separate provisional uncertainty scales, based on existing tolerances, not blanket allowances. Use only with documented error bounds for selected geometry backend; if near threshold and exact comparison unavailable, produce indeterminate rather than claim pass/fail based on epsilon. Does not legalize an overlap, boundary excess, narrow gap or missing wall. Validate against numeric bounds/backend precision; if unsuitable, revise policy and tests rather than masking errors. Exact equality at inclusive limits acceptable when established. Tolerances cannot be inflated to suppress violations.

Operational execution limits separate from architectural TOML (host passes immutable EvaluationOptions). Proposed starting caps for prototyping, not tuned or committed runtime defaults:
- max input bytes 1 MiB; max room objects 128; max openings 512; max vertices per polygon 256; total submitted vertices 4096; max absolute coordinate 100000 project units.
- max navigation vertices/edges and search-state operations explicitly bounded and configurable by trusted host; choose actual thresholds after prototype complexity measurement. Prefer deterministic work budgets plus a wall-clock watchdog; wall-clock timeout can vary by hardware and must be recorded.
- compact result target ~100 essential findings default, with mandatory failure counts and detailed full-report retrieval; do not truncate semantic evaluation or make failure list inaccessible. Resource limit vs architectural rejection distinguished. Input too large reports resource rejection; dependency analysis budget exhausted yields blocked, mandatory verdict undetermined unless known fail. No solver worker/retry counts, refinement time budget or random seed.

Numeric invariants and structural policy cannot be changed by candidate. Runtime options affect coverage, not acceptance semantics; record resolved resource limits with result. No new dependency selected in this document. Exact representability and geometric proof behavior require experiment fixtures in later work.

## 7. Loader and validation behavior

Recommended simple API (names conceptual):

    parse_policy_toml(document) -> PolicyDraft
    resolve_policy(draft, authorized_overrides?) -> EvaluationPolicy
    resolve_requirements(requirements, policy) -> ResolvedRequirements
    evaluate(candidate, resolved_requirements, policy, options) -> EvaluationResult

Keep file access at adapter, use Python's standard tomllib for TOML syntax parsing; typed schema may use domain dataclasses or existing validated boundary support, without pulling in V2. Strict finite numeric types (booleans not numbers, no coercion), explicit lists/enums, reject unknown schema/fields/IDs, duplicate TOML keys and reserved values. Do not treat unavailable required fields as defaults hidden in evaluator functions. Missing optional fields are documented applicability, not arbitrary fallback. Defaults shipped in one draft policy source, code owns structural behavior and method constants. Typed policy resolves overrides/size lookup/inheritance before evaluators; per-run parameters immutable. Policy field provenance tracked from bundled/authorized override and source family in docs.

Validation matrix:
- Schema version exact1, profile id stable, units exact10. Coordinate resolution positive documented grid and valid uncertainty within plausible precision; operational caps positive separately.
- Every supported nonhall type and all three sizes present; min <= max, dimensions >0, min areas sufficient for mandatory minimum ordinary rectangle square/garage rectangle where that witness contract is used; min/max consistent with dimensions. Optional preferred bounds present as pair inside hard range. No forced non-overlapping adjacent size bands needed; shared boundary values valid. If veranda area/dimension feasibility needs richer definitions, validate necessary simple relation only.
- Inventory count bounds integers ≥0, min <= max; supported baseline role requirements maintained; ensuite cap within domain support. Hall not listed as policy count range. Actual request list checked for count and links.
- Recess width/depth ratio positive, nesting integer nonnegative with supported semantics. FP-05 preferred recess ratio < hard max to avoid invalid blend; explicit rejection if violated.
- Required exposure lengths positive and appropriate type maps. Front from resolved trusted requirements, no duplicate front in policy.
- Clear width and aperture minima positive; role width bounds ordered; min end clearance nonnegative, window spacing nonnegative; walking body fits legal ordinary required pedestrian aperture minima (strict inequality if numerical clearance semantics require positive residual); hallway width >= walking body; verify garage aperture width vs required vehicle model. Type override merges only allowed named keys, no fallback from unknown types.
- Quality registry exact IDs and correct domain owners; all 27 draft entries present; no hard rule IDs accepted in scoring.rules. Rule-specific expected settings mandatory if enabled; unknown nested fields/route IDs raise error; weights finite/nonnegative, meaningful blends, degenerate zero-only handled as explicit exclusion, no divide by zero. Ratios and score bounds finite; forward thresholds ordered; bounded share thresholds in [0,1], scores in [0,100]. OP-09 preferred >= hard minimum; equality means preference component not applicable; reject preferred below required threshold. OP-12 cap in [0,100]. CI-06 detour >=1, path thresholds nonnegative, zero>preferred; CI-08 penalties [0,100]. Relation min/max optional when one-sided, at least one supplied, min<=max; no zero denominator group. Validate subfamily positive weights where applicable; all disabled choices reported.
- Trusted requirements do not weaken policy; if size overrides or strict room-area requirements conflict with hard bands, reject as requirements conflict (intersection with global bounds when permitted by contract, never replacement to weaken). Explicit occupied-area limits are conditional requirements, not policy default.
- Policy errors structured field paths and messages (e.g. scoring.rules.CI-06.routes.living_to_bedroom.zero_length must exceed preferred_length). Return configuration rejection separately from candidate quality or invalid architecture. No auto-fixing or falling back to old settings.

### Example authorized weight override (partial layer)

    [scoring.weights]
    circulation = 30
    room_shape = 9

    [scoring.rules."CI-06"]
    weight = 65

    [scoring.rules."CI-06".routes.living_to_common_bath]
    preferred_length = 40
    zero_length = 90

No evaluator code adjusted; all mandatory CI rules still apply. Example independent preferred sizing opt-in:

    [room_sizes.bedroom.medium]
    preferred_min_area = 1200
    preferred_max_area = 1400

The hard 1100–1500 range remains. Explicit zero weight different from enabled=false; first allows diagnostic evaluation, second excludes execution of that quality rule. Scope is authorized operator only, not submitted JSON.

## 8. Requirements templates — safe conversion of P-03-A presets

Use bundled default documents, not saved local UI state. Both Full and Average use medium size and 220×165 envelope, origin [0,0] and default front south, as in note 02. No aspect ratio, no separate land dimensions, no prescribed hallway count, no target coverage. Use exact source room IDs and human names, type field named type (not legacy room_type). Full has 10 rooms (3 bedroom,1 common bath,1 ensuite,1 living,1 kitchen,1 dining,1 veranda,1 garage); Average has 8 (2 bedroom,1 common bath,1 living,1 kitchen,1 dining,1 veranda,1 garage). No hallway supplied, but producers can add auxiliary hallway polygons. Full owner association left unspecified as old preset has no trusted bedroom mapping; producer chooses one valid owner and actual closable connection demonstrates it. A user may fix attached_to explicitly. If requirements request a garage, vehicle-access opening required by baseline DM-03; no forced garage–living door or rear secondary entry. Windows quality by default unless explicit trusted requirement.

Illustrative compact TOML for requirements.default.toml, separate from policy (implement later):

    schema_version = 1
    size = "medium"
    rooms = [
      {id="bedroom_1",type="bedroom",name="Bedroom 1"},
      {id="bedroom_2",type="bedroom",name="Bedroom 2"},
      {id="bedroom_3",type="bedroom",name="Bedroom 3"},
      {id="bathroom_1",type="bathroom",name="Bathroom"},
      {id="attached_bathroom_1",type="attached_bathroom",name="Attached Bathroom 1"},
      {id="living_room_1",type="living_room",name="Living Room"},
      {id="kitchen_1",type="kitchen",name="Kitchen"},
      {id="dining_room_1",type="dining_room",name="Dining Room"},
      {id="veranda_1",type="veranda",name="Veranda"},
      {id="garage_1",type="garage",name="Garage"},
    ]

    [buildable]
    front = "south"

    [buildable.rectangle]
    width = 220
    length = 165
    origin = [0,0]

Average removes bedroom_3 and attached_bathroom_1. Canonical contract converts rectangle to polygon and resolves sizes. Additional nonrectangular buildable example from note 02 is valid as contract shape, not proof that any specific floor plan will satisfy it. No default candidate generated. A separate future fixture task can provide hand-authored valid and invalid sample plans.

## 9. Implementation readiness and verification

This planning step is intentionally limited to the architecture and companion policy draft. Draft verification: Python standard-library tomllib parsed the TOML; a focused comparison verified all 24 area pairs, eight room minimum dimensions, garage minimum length, hallway minimum clearance, eight nonhall inventory ranges against the shipped V2 source, all 27 consolidated quality rule IDs, and the global/local weight totals. This is data/syntax verification, not a typed loader, actual rule evaluation or repository-wide test run. Before implementation:
1. Finalize precise usable-core minimum semantics, recess topology enumeration, corridor transition and vehicle access model, exact geometry or bounded proof strategy, route endpoints and numerical uncertainty. Make mandatory proof failures distinguishable from unknowns.
2. Implement typed policy schema/loader and registry on V3 own domain, then actual default TOML/presets in experiment directory. Adopt only verified thresholds; keep unresolved new ones documented as provisional. No changes to Core or V2.
3. Focused checks: parse all own default/preset documents; exact room size/count values; invalid field/negative/nonfinite weight/missing required table/invalid range/contradictory request; verify immutable resolved snapshots; precedence and partial overrides; normalized scores; N/A vs blocked; input precision and min/max equality; candidate cannot supply config. Include regression for all quality IDs and rule owners. Resource and scoring calibration on intentionally varied polygons including L-shaped rooms, valid no-hallway plan, privacy failure, irregular exterior, garage and sparse but valid coverage.
4. Lab integration and UI design next: workspace Core-independent launcher flag, simple input/canvas and evaluation page, operator-controlled config separate from producer candidate. Later implementation planning establishes actual manifests, paths, config editing UX, tests and staged delivery.
5. Compare inherited quantitative settings against any newly verified source differences at implementation time. No new dependency, no copied saved state or generic migration.

Known limitations: this document provides a numerical design and provenance, not a tested policy loader or runtime assurance. Initial weights and new thresholds are not calibrated. Old policy values are project conventions, not building-code certification. The draft contains desired parameter coverage for unresolved geometry and quality metrics; their uncertainty must be surfaced honestly until implemented. The numeric contract and operational budgets require validation. The initial default reserves SI-01 for explicit preferences, so effective local weights can differ from configured ones; record applicability. The user can tune all meaningful scoring thresholds and weights without rewriting evaluation feature code, but no score or setting grants permission to bypass structural validity.

The result is one independent policy source for the evaluation-only experiment, reusing months of previous project research without bringing old generation strategies into the new authority.
