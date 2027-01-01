# V3 / T-04-A — domain architecture and data contracts

Status: proposed technical design for review, documentation only.  
Predecessor: [01 — Consolidated evaluation specification](01-consolidated-evaluation-specification.md).  
Repository baseline inspected: `5a083d84250ac409484b17af37113e3437c808f1` on v3; original Core baseline `85799d68522c35065b88b01114f401f48d059bfd`.  
Proposed experiment: **T-04-A — Independent Floor Plan Evaluation**, package `t04a`, workspace `v3`. Experiment identifier is a recommendation, not a registered manifest.

## 1. Confirmed decisions and scope

The user confirmed:
- Supported rooms are rectangles and simple rectilinear polygons (L-, U-shaped and other orthogonal arrangements). Diagonal room walls are deferred.
- Accept an already established buildable rectangle or polygon. No calculation of buildable land, setbacks, or usable construction space. Buildable boundary itself may have diagonal edges and need not be convex.
- The producer chooses footprint, arrangement and number of hallways (including zero). Accessibility, privacy, circulation and efficiency are evaluated, not enforced by prescribing hall count or arrangement.
- Measure utilization of the supplied buildable space; do not require a universal minimum coverage or imply more coverage is always better.
- Keep Small/Medium/Large room size categories and configurable minimum and maximum limits. Basic doors, windows and traversable passages remain in scope, per earlier decision.
- Evaluation configuration is a separate, independent TOML document; selectively reuse relevant P-03-A values and presets, not its solver/refinement/post-processing structure.
- Workspace V3 has no dependency on FPG Core. Existing Lab launcher should eventually support both Core-backed and Core-independent workspaces without breaking V1/V2.
- UI (requirements/input and canvas, evaluation page) and AI integration are later concerns. The evaluation framework has no generator-specific API or behavior.

This note proposes the domain vocabulary, data ownership, logical schemas, validation phases and public computational contract. It does not finalize individual geometric algorithms, score formulas/weights, runtime dependency selection, UI, persistence implementation or tool/AI integration.

## 2. Existing code: useful patterns and incompatibilities

| Existing implementation inspected | Useful pattern | Why not reuse as V3 runtime |
|---|---|---|
| `src/fpg_core/domain/geometry.py` | Point, Segment, Polygon immutable value objects | V3 needs explicit units, finite/precision contract, ring semantics; no import of old Core. |
| `domain/floor_plan.py` | Room identity/type/polygon, opening endpoints and connected IDs | FloorPlan also contains solver placeholders, parent reference, transformation metadata and identity redirects; mutable lists; boundary conflates generator floor with plan. |
| `domain/floor_plan_spec.py` | Nine room-type enums, stable IDs, size constraints, separate specification | FloorSpec is width/length; RoomSizeSpec uses a selected rectangular width axis; generation relations are AND/OR adjacency restrictions, not independent outcome-based criteria. |
| `floor_plan_preprocessing/contracts.py` | RequestedRoom vs resolved room specification | PreparedGenerationInput includes candidate grids, hallway inventory and aspect-ratio floor selection; irrelevant to submitted floor plans. |
| `domain/buildable_space.py` | Distinguishes polygon and directional land sides | Land/road/setback/search contracts are not needed; V3 consumes permitted boundary as supplied. |
| `domain/walls.py`; `geometry_analysis/{wall_analysis,wall_association}.py` | Atomic spans, split at owner changes, merge collinear equal-ownership spans, actual opening-wall match | Existing wall analysis quantizes coordinates and considers union of all rooms; V3 must avoid hidden snaps and distinguish outdoor/semi-outdoor spaces from interior envelope. |
| `floor_plan_scoring/{contracts,types}.py` and `domain/execution.py` | Explicit request, typed status/findings/metrics, result/details/metadata envelope | Current request depends on FloorPlanGenerationSpec; single critical failure/skip semantics and legacy score status insufficient to establish all mandatory rules. |
| `fpg-lab/workspaces/v2/infrastructure/inputs.py` and `experiments/p_series/p03a/presets.py` | Strict input-model parsing; P-03-A one house-size selection and reusable presets | Requires old Core enums, rectangular floor and aspect ratio. Per-room size overrides not supported in P-03-A; can be introduced cleanly in V3. |
| `fpg-lab/workspaces/v2/core/fpg_core/generation_defaults.toml` and P-03-A `configuration.py` | Effective sizing tables and opening/evaluation settings; local profile ownership | P-03-A merges generation defaults and profile schema upgrades. V3 should copy only selected data into new TOML, not load from Core or inherit migration machinery. |
| `fpg-lab/workspaces/v2/infrastructure/visualization/floor_plan.py` and `openings.py` | Canvas consumes room rings/opening endpoint pairs, IDs and display style | Existing payload adapter assumes old serialized geometry and supplies rectangular floor width/length; V3 adapter should supply true bounds and permitted polygon without changing evaluated coordinates. |
| `fpg-lab/src/fpg_lab/foundation/serialization.py` | Dataclasses/enums/mappings -> JSON, finite-number checks | A generic serializer is suitable for Lab persistence, but an explicit versioned public DTO codec must enforce types, duplicate keys and deterministic representation. |

Paths abbreviated relative to `src/fpg_core/` or Lab paths indicated. The code review was static, not an execution of P-03-A or a verification of local saved overrides.

## 3. Domain boundaries

The three independent inputs are fundamental. Only trusted host code selects and resolves requirements/configuration; the plan producer provides candidate geometry.

| Domain object | Ownership | Purpose |
|---|---|---|
| EvaluationRequirements | User/host, trusted | Buildable boundary, approach/orientation, requested room IDs/types and size categories, requested associations and optional area/opening constraints. |
| EvaluationPolicy | Host-selected TOML, trusted | Architectural rule thresholds, allowed types, sizes, opening policies, enabled quality checks and eventual aggregation settings. |
| FloorPlanCandidate | External producer, untrusted | Room polygons, stable room IDs, opening segments/types/roles. No authoritative area, wall topology, score, or rule overrides. |
| ResolvedRequirements | Evaluator preparation, trusted derivative | Validated input requirements + exact effective room-size/policy limits, used by every evaluator. |
| SpatialAnalysis | Per-evaluation derived facts | Checked polygons, indexed rooms, union footprint, walls, exposures, adjacency, opening matches, routes and clearance facts. |
| EvaluationResult | Evaluation engine output | Determinate/indeterminate validity, per-rule outcomes, evidence and optional scores; no modified floor plan. |

The candidate must never supply a second buildable boundary, size category, user requirements, score or policy override that could evade the trusted evaluation context. If a consumer wants to share requirements with a producer, serialize a read-only view of the resolved specification; submission/evaluation still use the host-owned copy.

Suggested entry point (illustrative pseudocode; not actual API):

    evaluate(candidate: FloorPlanCandidate,
             requirements: EvaluationRequirements,
             *,
             policy: EvaluationPolicy,
             detail: DetailLevel = SUMMARY) -> EvaluationExecution

External parsing functions accept JSON candidate and JSON/TOML requirements; policy loader accepts TOML. Computational entry point receives typed immutable values, not paths, API requests, mutable UI state or filesystem I/O. A higher-level convenience function may decode raw documents and return a structured invalid-input response; it must not bypass validation.

## 4. Geometry primitives and coordinate semantics

### 4.1 Canonical units and frame

Retain FPG unit convention: 10 project length units = 1 metre; 100 project area units = 1 square metre. No per-room unit changes; schema version 1 uses project units only, including opening widths and boundary points. Wire metadata may say `"units": "project"`; if provided it must match. Never infer units from magnitudes. Numeric coordinates are finite JSON/TOML numbers; bool, strings, NaN and Infinity are invalid.

Use a shared Cartesian plane. x increases right; y increases rearward (front direction -y by default for a road-aligned reference). Buildable polygon and candidate use identical origin/frame; no automatic translation, rotation or fitting. Negative coordinates are allowed. Canvas flips y for display only. Directional rules need explicit trusted front orientation: initial schema uses one cardinal-facing direction (south/front = -y default, north = +y, west = -x, east = +x); for a diagonal site edge, user can choose nearest intended orientation or later explicitly extend trusted orientation to a vector. Do not rotate room walls to infer orientation. Distinguish physical wall outward normal from whether a wall is visible toward front/rear; placement/exposure algorithms later.

### 4.2 Numeric representation decision

Recommend explicit, versioned coordinate precision rather than hidden rounding. Proposed default resolution **0.01 project units (1 mm)**. Parse coordinate numbers exactly as decimal tokens (or an equivalent checked numeric conversion) and represent grid-aligned values internally as integer ticks, with one unit = 100 ticks. Accept whole/fractional values representable on this grid; reject finer coordinates with a clear field-specific input finding, rather than snap. This is contract precision, not the old CP-SAT coordinate search step. The chosen precision is a proposal, not a previously configured requirement; validate its adequacy before freezing the schema. Trusted buildable input may contain diagonal edges, so intersections and derived geometry may yield fractional tick positions; retain sufficient precision in calculations and document tolerances rather than rounding them to the submitted grid.

Alternative if testing shows that import precision is too restrictive: adopt bounded finite decimal coordinates and a documented robust numeric strategy with no geometry-changing normalization. Do not mix a rounded wall topology with unrounded room polygons. Distinguish coordinates, topology tolerance, and area tolerance; never use the same tolerance number indiscriminately for distances and areas. Numeric robustness must not turn a narrow gap into an opening or a positive-area overlap into adjacency. The evaluation policy defines tolerances, not the producer, with validation of compatible bounds.

### 4.3 Core value objects

| Type | Fields | Invariants / use |
|---|---|---|
| Point2 | x, y | Finite canonical project coordinates. |
| Segment2 | a, b | Two distinct points; actual length derived. Opening segment must be axis-aligned. |
| Polygon2 | vertices tuple | Single exterior ring, simple, positive area. Implicit closure; no holes in submitted room/buildable objects initially. |
| RectilinearPolygon | validated Polygon2 | Axis-aligned edges; no self-touch, crossings or backtracking. At least 4 nonredundant vertices. |
| RectangularBounds | origin, width, length | Convenience trusted input form, positive finite dimensions; convert to Polygon2. |
| DerivedRegion | one or more polygons with holes where applicable | Internal analysis/evidence only (e.g. footprint union, outside region, voids); never confuse with submitted room polygon. |
| RoomId / OpeningId / RuleId | stable string aliases | Identity separate from display name; no case folding or trimming silently; bounded length and syntax. |

Wire representation: use concise coordinate pairs `[x,y]` and polygon array `[[x1,y1],...]`. Internal named immutable objects ensure clarity. Do not repeat area, bounds, width, perimeter, vertex count or coordinate scale inside every room. Accept optional repeated final vertex equal to first as a representational alias; remove it. Normalize winding and starting vertex for deterministic comparisons, remove strictly redundant collinear points only if spatial shape is unchanged. Reject other duplicate vertices, zero edges, self-intersection, spikes or non-axis-aligned room edges. A valid U-shaped polygon is simple and hole-free; holes in individual room polygons are outside v1, but analysis must detect holes in the union. A buildable polygon can be concave or diagonal, but must be simple, hole-free and positive area; multi-region sites or excluded islands can be future extension.

Do not force rectangular aspect ratios, split an L-shaped room into rectangles, snap near contacts or close gaps. Axis-aligned boundaries permit precise shared intervals. Points/segments have no positive area; point-touch is not a valid wall span. A buildable edge may coincide with occupied room edge; boundary contact is allowed subject to supplied requirements, no extra setback. The room union is evaluated against actual polygon containment, not just bounding box or area.

## 5. Trusted requirements contract

### 5.1 Shape

Proposed wire schema version 1 (JSON example; equivalent TOML presets allowed):

    {
      "schema_version": 1,
      "buildable": {
        "polygon": [[0,0],[140,0],[140,80],[110,110],[0,110]],
        "front": "south"
      },
      "size": "medium",
      "rooms": [
        {"id":"living_1","type":"living_room"},
        {"id":"bedroom_1","type":"bedroom"},
        {"id":"bathroom_1","type":"bathroom"},
        {"id":"kitchen_1","type":"kitchen","size":"small"}
      ]
    }

Equivalent rectangle shorthand for buildable only:

    "buildable": {"rectangle":{"width":140,"length":110,"origin":[0,0]},"front":"south"}

Exactly one of polygon or rectangle; omitted origin defaults to [0,0]. Canonical requirements store polygon only. No raw land polygon, setbacks, road classification, floor-search limits or generated floor aspect ratio. The provided dimensions are already buildable space. Front direction is explicit in resolved requirements; a documented default south may be applied for convenience to rectangular/P-03-A-style presets. Arbitrary polygon input uses same shared frame.

### 5.2 Requested rooms and identity

| Field | Required | Semantics |
|---|---|---|
| id | yes | Unique stable ID chosen by user/host; candidate must use exact match. |
| type | yes | One of the nine known residential RoomType values. |
| name | no | Human display label only, not identity. |
| size | no | Override default house size for this room, one of small/medium/large. |
| attached_to | conditional | Allowed for attached_bathroom only, optional trusted desired bedroom ID. If present, must identify a requested bedroom. |

Retain exact room-type values from old Core: bedroom, bathroom, attached_bathroom, living_room, kitchen, dining_room, hallway, veranda, garage. Requested nonhallway rooms are an exact inventory by default, one entry per required instance (not just counts). Users may enter room counts in UI/presets and expand them into IDs once on trusted side; no need for a second alternative representation in canonical request. Optional features are requested only when wanted; if optional inventory is added later use a distinct explicit allowance, rather than silently treating an extra room as permitted. Proposal: freely allow producer-created hallway IDs as auxiliary circulation, and only hallway type by default; no prescribed hallway count. A producer-created hallway must not collide with required room IDs and must satisfy geometry and functional rules. No implicit extra bedrooms/garages. If hallway required under a special future user requirement, this is an opt-in requirement, not default.

Attached bathroom association: explicit requested mapping if user supplied; otherwise producer can choose an owner via `attached_to` supported by actual connected closable door. Require exactly one bedroom association, no additional public/exterior access, no self-link. Do not assign by incoming list order. Association is checked against the trusted request, and actual opening verifies it. No extra stored owner on ordinary rooms.

House-size default is required in initial presets and resolved to each requested room; per-room override allowed, unlike P-03-A. Hallway has special clearance policy independent of size; do not inject size bands into hallway count.

### 5.3 Optional constraints

Optional user area min/max/target may be added as a small typed section (e.g. `area_limits` with `min_occupied_area`, `max_occupied_area`, `preferred_occupied_area` in squared project units). Omitted means no universal area target. A preferred area is not a mandatory bound. Mandatory special entrance/window requirements may be specified by stable room ID and allowed opening role, using typed declarative data; initial version need not expose a general expression language or arbitrary rule DSL. Existing policy can supply default mandatory requirements. Distinguish strict user requirements from soft quality target values. An optional input must not silently downgrade an existing mandatory policy rule.

Requirements validation includes supported types/counts, unique required IDs, valid size, valid polygon/orientation, valid requested associations, limits order and finiteness. Check simple necessary feasibility such as sum of required minimum areas <= buildable area, adjusted for clearly defined included/excluded outdoor spaces (when all occupy envelope), and sum vs explicit cap. If infeasible, report specification conflict without blaming candidate; do not claim feasibility from passing necessary checks. Do not select a smaller floor or change room category to make requirements fit.

## 6. Candidate contract

### 6.1 Canonical shape and sample

Candidate schema contains only what producer controls. This is a complete wire-shape example corresponding to the requirements above, **not a certified passing floor plan**; evaluator implementation and thresholds are not yet available.

    {
      "schema_version": 1,
      "rooms": [
        {"id":"living_1","type":"living_room",
          "polygon":[[0,0],[50,0],[50,40],[0,40]]},
        {"id":"bedroom_1","type":"bedroom",
          "polygon":[[0,40],[50,40],[50,70],[0,70]]},
        {"id":"kitchen_1","type":"kitchen",
          "polygon":[[50,0],[80,0],[80,30],[50,30]]},
        {"id":"bathroom_1","type":"bathroom",
          "polygon":[[50,30],[70,30],[70,50],[50,50]]}
      ],
      "openings": [
        {"id":"entry_1","kind":"door","role":"main_entrance",
          "segment":[[10,0],[22,0]],"rooms":["living_1"]},
        {"id":"door_1","kind":"door","role":"connection",
          "segment":[[10,40],[18,40]],"rooms":["living_1","bedroom_1"]},
        {"id":"door_2","kind":"door","role":"connection",
          "segment":[[50,12],[50,20]],"rooms":["living_1","kitchen_1"]},
        {"id":"door_3","kind":"door","role":"connection",
          "segment":[[50,31],[50,39]],"rooms":["living_1","bathroom_1"]},
        {"id":"window_1","kind":"window","role":"daylight",
          "segment":[[0,50],[0,58]],"rooms":["bedroom_1"]},
        {"id":"window_2","kind":"window","role":"daylight",
          "segment":[[80,10],[80,18]],"rooms":["kitchen_1"]},
        {"id":"window_3","kind":"window","role":"daylight",
          "segment":[[70,41],[70,46]],"rooms":["bathroom_1"]}
      ]
    }

Rooms can alternatively be L- or U-shaped by listing boundary vertices in order; no separate shape type or per-rectangle fragments. Example bedroom L shape representation: `[[0,40],[50,40],[50,55],[35,55],[35,75],[0,75]]` (illustration only; replacing geometry in existing example would require reevaluating all relationships). Candidate has no `boundary` field because footprint is derived from room polygons, avoiding redundant/conflicting geometry. No duplicated buildable area, precomputed walls, hints, metadata or solver provenance. `openings` required (empty array allowed syntactically, later violations if required openings missing). Candidate may have optional name for auxiliary hallway/display only; trusted labels take precedence for requested rooms.

Example size interpretation: living 2000u², bedroom 1500u², kitchen 900u² (above small band max 800u²), bath 400u². Thus sample deliberately demonstrates a potential sizing violation. It is useful for parsing and evaluation-contract illustration, not a known-good fixture. Actual geometry has enough shared span for listed doors; architectural constraints still need to run.

### 6.2 Opening representation

Separate physical kind from purpose:
- `kind`: door (closable), passage (open/cased, no leaf), window (nontraversable).
- `role`: connection, main_entrance, secondary_entrance, daylight, vehicle_access (last is proposed basic role for garage geometry; no turning/swing simulation).
- `segment`: two distinct endpoints on a straight nominal boundary, in the exact same coordinate frame.
- `rooms`: declared owner IDs; actual ownership must be independently derived and compared. Exterior interface uses one room ID and implied exterior, internal uses two distinct IDs. No fictional 'outside' room in producer inventory. Normalize pair ordering and segment direction only for canonical form. Width equals segment length, not a repeated submitted field.
- A window cannot be a graph edge. A door assigned daylight, or window assigned connection/main entry, is invalid. Interior connection normally has exactly two owners. One-owner exterior passage allowed only for defined open/semi-outdoor interface or appropriate role according to policy. A garage vehicle aperture is not automatically a pedestrian graph edge; treat as vehicular interface and evaluate separate pedestrian route only if required or safely represented by a suitable pedestrian opening. No height/sill/swing/leaf handing, glazing area or materials in initial scope.

| Role | Kind | Ownership / semantics |
|---|---|---|
| connection | door or passage | Two real adjacent rooms; verified wall span; private spaces require closable door where policy says. |
| main_entrance | door or passage | One exterior-facing room, actual connection to exterior. Entrance through veranda modeled as exterior-to-veranda marked main entrance and a separate verified veranda-to-interior door, not a fictional exterior shared door. |
| secondary_entrance | door | One actual exterior-facing owner; optional unless trusted requirement. |
| daylight | window | One indoor room, exterior-facing wall or specifically permitted living–open-veranda interface. |
| vehicle_access | door or passage | One garage, actual exterior-facing usable aperture. |

These are **proposed** role semantics. Prior Core represents cased passages as door with special purpose and sometimes main entrance with two owners (living/veranda); V3 makes exterior access explicit and lets adapter translate only when semantics are preserved. Model a veranda as an allocated semi-outdoor space with polygon and intentionally open edges; instead of assuming every outer edge is traversable, require explicit opening/passage segment for relevant exterior crossing. Initial role table permits a veranda's exterior main entrance passage; additional intentionally open exterior edges could be represented by an optional `exterior_access` role if needed, not treated as doors by default. A covered veranda counts toward allocated footprint but distinguish indoor floor area. Windows onto veranda can only be considered daylight opportunities where veranda has qualifying open exterior access/exposure; no light simulation. This is important so a veranda cannot mask an interior void or fabricate exterior access simply by type label.

Actual derived wall model includes atomic spans with endpoints, orientation/normal, owner IDs, wall/exposure class and deterministic derived ID. Classes: indoor–indoor partition, indoor–outside, indoor–semi-outdoor interface, semi-outdoor–outside boundary, enclosed-hole boundary. Hole boundaries are not automatically exterior. Candidate never supplies authoritative wall IDs; match segments to independently derived contiguous eligible span (including merged collinear owner-equivalent intervals). Report mismatch/ambiguous owner/scope and reject location. Derive semantic classes using room types, topology and trusted policy; distinguish allocated footprint union versus enclosed interior boundary. For present scope veranda is only semi-outdoor type; do not add extensibility for arbitrary occupancy types until needed.

### 6.3 Derived areas and spatial facts

One shared analysis supplies:
- Allocated footprint = union of all valid room and auxiliary space polygons (including veranda/garage), no overlap double count.
- Indoor enclosed area = union of indoor rooms; garage count as indoor enclosed unless later explicitly modeled otherwise. Report veranda separately.
- Total allocated footprint area, outside area and in-bound allocated area. Buildable utilization = area of allocated footprint intersecting permitted polygon / valid buildable area. Also report outside area and total area; invalid plan cannot hide overflow behind utilization percentage. No universal minimum.
- Internal efficiency is distinct: unallocated enclosed voids/recesses, corridor share/utilization, usable vs unusable area. Do not count all outside-but-permitted land as dead space. Occupied area may differ from roof/physical wall measurement; these are nominal 2D allocation measurements only.
- Actual wall intervals, adjacency (positive shared boundary), exposure, geometric relationships, opening matches and traversability. Required routes use valid openings, not touching walls.
- Per-room actual area/perimeter/bounds; usable width or clearance region measured by defined algorithm, not simply shortest bounding-box side. Derived metrics may include nonrectilinear internal evidence regions when clearance algorithm requires them.

All facts depend on checked inputs. Do not use overlapping/invalid polygons for a fabricated downstream topology. Per-room independent measurements can continue when valid for that room.

## 7. Evaluation configuration

The policy is separate from requirements, candidate and runtime controls. One bundled `configuration.default.toml` owned by T-04-A initially; load/validate explicitly, optional authorized overrides via existing Lab layering pattern. No dynamic inclusion of V2 package, SQLite profiles, imported solver classes, or automatic migration from old schemas. Presets (Full/Average) are separate TOML documents converted to trusted buildable specification; retain room lists and size, convert prior max width/length to rectangle, remove aspect ratio constraint. P-03-A shipped defaults derive from old V2 Core; copy relevant numerical policies as provenance-tagged V3 data with review, not a cross-workspace reference at runtime.

Illustrative TOML fragment (in project units; not a complete runnable policy):

    schema_version = 1
    profile_id = "residential-default"

    [numeric]
    coordinate_step = 0.01  # proposed input precision, not solver grid
    # explicit distance/area tolerances to be finalized

    [room_sizes.bedroom.small]
    min_area = 850
    max_area = 1100
    min_usable_width = 25

    [room_sizes.bedroom.medium]
    min_area = 1100
    max_area = 1500
    min_usable_width = 25

    [room_sizes.bedroom.large]
    min_area = 1500
    max_area = 2000
    min_usable_width = 25

    [room_sizes.hallway]
    min_clear_width = 10

    [rules.exterior_exposure]
    bedroom_min_length = 20
    kitchen_min_length = 20
    bathroom_min_length = 10

    [rules.inward_recess]
    min_width = 10
    max_depth_to_width = 1.0
    max_nesting = 1

    [openings.interior_door]
    min_width = 8
    min_end_clearance = 1

    [openings.passage]
    min_width = 9
    max_width = 25
    min_end_clearance = 0

The precise fields/naming and remaining policy data will be addressed in configuration-design phase. Prefer one source of truth for a limit. No duplicating same value as preprocessor min width, solver min width and evaluator min width. Separate minimum/maximum room area from preferred scoring bands and distinguish usable width/length limits from rectangular bbox values. User requested both configurable minimum and maximum; proposal: explicit `min_area`/`max_area` are mandatory resolved bounds for requested rooms, unless the profile explicitly names a distinct preferred band or conditional allowance. This refines planning note 01 DM-01/SI-01: do not silently interpret fixed max as a mere soft preference or carry post-process excess automatically. If a maximum *usable width* is configured, define its actual polygon measure before enabling; inherited sqrt(max_area) shorter-side limit is a rectangle-specific artifact, not automatically a valid width rule for L shapes. Garage minimum length/width and veranda minimum depth are meaningful special constraints. Hallway max length/width and coverage defaults are not retained as hard generic constraints.

Policy validation: complete required tables for supported room types/categories, finite positive sizes, min <= max, sensible opening ranges, consistent geometry precision/tolerances, thresholds ordered correctly, rule metadata keyed by stable known IDs. Reject unknown fields and unknown rule IDs rather than ignore typo. Optional quality checks may be enabled/disabled by authorized policy if data supports it. Structural hard invariants (valid geometry, containment, nonoverlap, trust boundary) cannot be silently disabled; any alternative evaluation profile must explicitly state scope, and result must record which checks apply. Score formulas and weights not selected now. Target rule thresholds may be calibrated in experiments. System does not treat imported values as certified standards.

## 8. Public exchange and internal types

Recommend three explicit DTO decoders and typed domain contracts:
- `parse_candidate_json(text) -> CandidateDecodeResult` (or equivalent structured input error);
- `parse_requirements(document) -> Requirements`;
- `load_policy_toml(document) -> EvaluationPolicy`.

Use schema version integer on each independently versioned document. Initial version is 1, independent of workspace/experiment ID. Reject unknown future versions, malformed JSON, duplicate keys, unknown fields, duplicate identifiers, invalid enum values, wrong types, too-large inputs, nonfinite values, excessive recursion. No coercion of numeric strings, booleans to numbers or silent fallback to defaults for missing required data. Accept harmless key-order/list-order variations; no reliance on order for associations. Stable identifier suggestion: bounded ASCII pattern `[A-Za-z][A-Za-z0-9_-]*` (case-sensitive), max 64 characters; display names separate and optional, Unicode allowed with length limits. Resource caps (document bytes, max vertices/rooms/openings and coordinate magnitude) are trusted operational bounds, not architectural preferences. Final numbers deferred until test inputs/performance requirements. Distinguish resource rejection from floor plan architectural rejection.

Internal domain objects immutable (frozen dataclasses/tuples or equivalent typed objects, deeply frozen maps when used). Decoding boundary models may use existing installed validation library if appropriate but domain does not depend on Pydantic or JSON serialization details. No mandatory new dependencies yet. A serializable DTO uses coordinate arrays, typed fields, enums as strings, finite numbers, no Shapely objects, custom Python class tags, raw arbitrary typed data dumps or NaN. Keep exact input JSON for replay only if host persistence chooses; store normalized canonical input and resolved policy snapshot for reproducibility. Canonical serialization deterministically sorts rooms/openings by IDs and stable map order, canonicalizes rings/segment endpoints/owner order, records schema version and units; avoid semantic conflation of display changes versus geometry changes. Hash candidate and requirements and evaluated policy snapshot (algorithm revision recorded separately); same canonical candidate and policy yield same semantic findings. Timing/run ID excluded from equality or hash of semantic results.

### 8.1 Validation layers

| Layer | Owner | Failure behavior |
|---|---|---|
| Decode | contracts/codec | Invalid submitted syntax/shape yields structured field error, no unsafe domain instance. Trusted decode/config failure is a configuration error, not candidate quality penalty. |
| Trusted semantic validation | requirements/policy | Invalid geometry/limits/associations, contradictory mandatory limits, missing required config; reject evaluation or report invalid requirements. |
| Candidate domain validation | input/geometry analysis | Candidate invalid (duplicate IDs, unsupported polygons/openings, missing required references etc.); collect actionable issues, allow independent safe checks. |
| Spatial analysis | spatial_analysis | Derive only available facts; invalid prerequisites block dependent results. Geometry algorithm failure is execution error or indeterminate, not pass. |
| Rule evaluation | evaluators | Mandatory violations and quality findings; no mutation/repair. |
| Aggregation | engine | Decide validity based on mandatory results; quality separately; preserve report coverage and blocked/error status. |

Normalization never changes semantic geometry. A producer omitting required room or providing out-of-bounds room is a rule violation, not an invalid user requirement. A malformed trusted config must never be corrected by evaluating candidate against guessed bounds. Candidate input failure should return structured result enough for consumer to identify parse error; exact API exception boundary to finalize later.

## 9. Result contracts (foundation, not final scoring design)

Inspired by existing FeatureExecution but independent definitions. Proposed top-level:
- `EvaluationExecution`: result + optional details + metadata.
- `EvaluationResult`: validity enum (valid, invalid, undetermined), run/coverage status, separate optional quality score, rule results, findings, essential measurements and provenance. Invalid if any mandatory failure known even if others blocked; undetermined if no mandatory fail but one or more required outcomes unavailable/error; valid only if every required applicable rule proven. No mandatory unknown counts as pass.
- `EvaluatorResult`: stable evaluator ID/version, execution status (completed, not_applicable, blocked, error), per-rule outcomes, local optional score with documented scale metadata (no global weight). An evaluator may complete with FAIL outcomes; execution status is not rule verdict.
- `RuleResult`: rule ID, classification (mandatory, quality, informational), outcome (pass, fail, measured, not_applicable, blocked, error), typed findings and relevant measurements. Mandatory applicability must be established: no eligible required target is FAIL or BLOCKED, not automatically N/A. Quality scores omitted when unavailable.
- `Finding`: stable rule ID and code, severity, subject refs (room/opening/boundary/requirement), concise message, optional structured actual/expected, unit, evidence reference/limited geometry. Prefer typed measurement list over arbitrary shape or unbounded verbose explanations; field path supports decode errors. Keep semantic code separate from human prose.
- `Metric`: stable name, value and unit, optional subject reference. Measurements are not automatically scores. Utilization is informational absent explicit target.
- `ExecutionMetadata`: schema versions, evaluator/policy revision/IDs, input fingerprints, duration, detail coverage. Immutable evaluation context bound to result so UI can mark results stale when candidate/requirements/policy changes.

Illustrative compact result (not a runtime output from implemented rules):

    {
      "schema_version": 1,
      "validity": "invalid",
      "quality_score": null,
      "findings": [
        {"rule_id":"DM-01","code":"ROOM_AREA_ABOVE_MAX",
         "subjects":[{"kind":"room","id":"kitchen_1"}],
         "actual":900,"expected":{"max":800},"unit":"project_unit_squared"}
      ],
      "coverage":{"mandatory_failed":1,"mandatory_blocked":0}
    }

Compact vs detailed projections share the same evaluation facts and validity. Do not expose giant polygons/routes/diagnostic grids for every successful item by default. Mandatory failure count and all essential failure references must remain accessible; if payload limited, explicit truncation and retrieval mechanism later. Detailed results may contain sanitized geometry witnesses and route/cut evidence; no arbitrary visualization/UI contracts in core result. Full report schema and scoring aggregation design next phase. No AI-specific prompt, agent token budget or tool-call wiring in evaluation package.

## 10. Module and dependency layout

Proposed V3 layout, subject to implementation planning; hierarchy adapted from existing Lab, not copying Core:

    fpg-lab/workspaces/v3/
      workspace.toml                         # later: explicit Core-independent mode
      README.md
      docs/tempory-planning-notes/
      infrastructure/
        evaluation/
          __init__.py                       # public operations and supported contracts
          domain/
            geometry.py
            rooms.py
            openings.py
            requirements.py
            candidate.py
            results.py
          contracts/                        # versioned external DTO/schema/codec
          configuration/                    # typed policy and validation
          spatial_analysis/                 # reusable facts, typed analysis context
          evaluators/                       # consolidated domain modules
          engine/                           # orchestration, applicability, aggregation
          reporting/                        # compact/detailed serialization
        visualization/                      # Lab adapter, not computational dependency
      experiments/t_series/t04a/
        experiment.toml
        configuration.default.toml
        requirements.default.toml
        requirements.average.toml
        __main__.py
        ...                                 # later: workflow and Lab pages
      tests/

Avoid empty generic scaffolding for unused features. Public API exposes supported types and entry points; shared domain includes facts/values common to multiple features, not algorithm details. Modules can be flattened when simpler. Dependencies flow from consumer/experiment -> evaluator public API -> engine/evaluator modules -> analysis/domain; domain doesn't import engine, filesystem, UI, AI or Core. Configuration/contract loaders depend on typed domain, not the other way around. Reporting consumes results; cannot mutate or recalculate validity. Geometry helpers belong under actual concerns (wall topology, regions, routes), not arbitrary cross-feature imports or broad utils dump. Computational package no NiceGUI, Lab-specific persistence, shared canvas, or `fpg_core` imports. Keep experiments responsible for startup, settings IO, run storage and UI.

Current Lab launcher `fpg-lab/src/fpg_lab/workspace_manager/worker.py` unconditionally inserts core root, calls find_spec and imports fpg_core to verify origin; discovery currently reads manifest id, legacy_layout and core_check. Later introduce explicit Core-independent manifest capability (e.g. requires_core=false), preserve existing defaults and fresh worker/process isolation for V1/V2. Core-independent worker must not import or resolve old Core accidentally; it skips only Core-specific verification, not generic workspace path/identity checks. Review core-path CLI and verifier behavior as dedicated integration task. No launcher, manifests or experiment registered by this planning note.

Lab V2 canvas adapter inspected: uses serialized boundary.points and room boundary.points, outputs ring arrays, floor width/length and bounds; opening category determined from fields/owner types. V3 adapter later renders true buildable polygon and candidate room polygons on same canvas; derive viewport bounds from extrema (including negative coordinates/out-of-bound candidate for diagnosis), unit label and orientation; translate explicit kind/role to visualization colors, never coerce or repair actual geometry. Reuse general canvas drawing where compatible, not V2's Core-bound payload adapter.

## 11. Verification plan and open decisions

Focused later tests (not executed now):
1. Parse/round-trip rectangle and concave/diagonal buildable polygons; negative origins; cardinal orientation; ring rotation/reversal; exact precision and finite numeric handling; no snapping.
2. Rectangle, L and U rooms; out-of-envelope geometry in concave notch; overlap and gap versus exact shared edge; point contact must not imply adjacency.
3. Same inventory, reordering, optional size override; missing required ID/type, duplicate IDs, unauthorized extra room, zero or multiple hallways; attached association mismatch.
4. Segment endpoints on shared wall, exterior wall, valid passage, off-wall/corner-crossing/owner mismatch and overlapping openings; actual main entrance via veranda; no window traversability; garage aperture role.
5. Derived polygon area and union including veranda; buildable utilization when valid and out-of-bounds candidate, internal void detection separate from unused buildable land.
6. Trust boundary: reject candidate policy/area/boundary overrides; invalid config separate from candidate; known mandatory failure and blocked/error produce correct validity outcomes; no quality compensation for invalidity.
7. Canonical fingerprints and deterministic semantic results; compact and detailed projections; no candidate mutation; run with Core unavailable after V3 launcher support.

Proposed decisions to verify before implementation:
- Exact coordinate precision/tolerance and supported coordinate magnitude (recommended 1mm input grid, no silent quantization).
- Usable-width/area definition for L/U shapes, physical role of veranda opening/exterior boundary and garage vehicle access (test with realistic layouts).
- Whether min/max area strict bounds versus explicit preferred bands need additional profile options; use strict limit names as above unless deliberately changed. Source 01 previously left max optional; this note recommends explicit configured maxima as compliance limits.
- Exact orientation schema beyond cardinal directions if required; not needed for initial aligned examples.
- Result score scale, per-rule weights, applicability and full configuration tables in next phase. Some rule code/subject/evidence names are design examples, not committed API.

No unresolved blocking user questions for planning. This note makes design recommendations under the user's agreed scope; implementation may refine details after verification. Prior 01 retains source catalog and historical thresholds; this 02 is the newer contract-specific refinement where they differ. No software, test fixtures, launcher behavior, Core or existing workspace settings changed. No runtime checks were run; local P-03-A overrides and real buildability/regulatory compliance were not verified.
