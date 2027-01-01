# V3 AI Communication Layer

The AI Communication Layer is a transport-independent interface for providing
trusted task facts and bounded architectural computations to external AI
consumers. It lives in `infrastructure/ai_communication` and depends on the V3
evaluation infrastructure. Evaluation does not depend on this package. The
layer does not generate or revise designs and does not implement a network
transport. It accepts partial candidates for bounded geometric assistance and
complete candidates for evaluation. An eventual MCP adapter should call this
public capability interface rather than evaluator internals.

This is a logical interface boundary, not a security boundary. The in-process
Python package does not isolate callers or defend against hostile code running
in the same process. The trusted host is responsible for constructing the
context and controlling which callers receive it. Sandboxing and physical
security isolation are outside this phase. Future AI consumers should use only
the published capabilities and communication contracts. This interface does
not prevent a harness with independent terminal or filesystem permissions from
accessing the repository; enforced isolation remains future work.

## Trusted task context

The host constructs a context from already-decoded `Requirements` and resolved
immutable `Policy` values using `create_task_context(requirements, policy)`.
Construction validates the inputs with the evaluator's existing trusted
requirements validation. The returned frozen `TaskContext` carries those
snapshots and a stable `id` derived from the communication schema version,
evaluator version, resolved requirements and policy fingerprint.

Capabilities take the context as their source of truth. They do not accept a
replacement policy, requirement set, scoring weight, tolerance or validity
criterion. If the host changes the requirements or policy, it creates a new
context. Consumers should retain the returned `context_id` when associating
information from separate calls.

The host can discover the implemented operations through `get_capabilities()`
or serialize their descriptions with `capabilities_json()`. A typical call
starts with `create_task_context(requirements, policy)` and then passes that
context to one of the exported capability functions.

The context is an in-process value, not a persisted session. The requirements
and policy are trusted evaluator domain objects and are not returned directly
in capability data.

## Communication contract

Every capability returns a typed `Response` with this public envelope:

```json
{
  "schema_version": 1,
  "capability": "get_candidate_format",
  "context_id": "<stable context fingerprint>",
  "status": "ok",
  "data": {},
  "limitations": []
}
```

`Response.to_dict()` gives a JSON-safe representation. Optional `data`,
`limitations`, and `error` fields are omitted when absent or empty. Errors use
`{"code": "...", "message": "...", "fields": [...]}`; `fields` is omitted
when no input field applies. The operation status describes capability
execution, not the floor plan's architectural validity.

| Status | Meaning |
| --- | --- |
| `ok` | The capability completed and returned its result. |
| `invalid_input` | A supplied selector or option is malformed or unsupported. |
| `unavailable` | The requested trusted information does not exist or cannot be resolved. |
| `partial` | Some requested information is available, with gaps stated in limitations. |
| `resource_limit` | A documented bounded computation or input limit was reached. |
| `internal_error` | Capability execution failed unexpectedly; internal exceptions and paths are not public data. |

Evaluator statuses retain their own meanings: `valid`, `invalid`,
`undetermined`, `not_applicable`, `blocked`, and `disabled`. A successful
`evaluate_candidate` operation can report an architecturally invalid candidate;
operation status describes execution, while `data.validity` is the canonical
evaluator result.

Public payloads use project units (10 units per metre; areas in square project
units). X and Y are fixed coordinate axes. The trusted cardinal front
orientation identifies the front side without rotating those axes. Accepted
coordinates use the 0.01 project-unit grid.
Unavailable measurements are represented as absent or unavailable, never as
zero. Serialization rejects non-finite numbers and unsupported Python objects.
Data is returned as deliberately limited dictionaries and lists, not evaluator
domain objects, Shapely geometries or mapping proxies. IDs preserve existing
room and rule terminology.

Candidate input has no caller-supplied candidate ID. `Provenance` identifies the
candidate with `candidate_fingerprint` and records `evaluator_version`,
`requirements_fingerprint`, and `policy_fingerprint`. The communication context
adds `context_id` for the exact trusted task snapshot. `evaluate_candidate`
creates an `evaluation_id` from the context and canonical provenance; the ID
refers to that result snapshot, not a mutable “latest design.”

The MCP experiment runtime also returns an experiment-scoped
`candidate_reference` after retaining successfully parsed geometry in its
existing deduplicated candidate store. The runtime retains at most 256 distinct
geometries first submitted through assistance calls. At that limit, direct
assistance still runs and returns its analysis without a reusable reference.
Previously issued references stay available for the active experiment. A
canonical document that would exceed the parser's size limit has no reusable
reference. MCP
candidate tools accept either a new `candidate_document` or a retained
reference. A changed design requires a new document submission and gets a
different reference. These references do not exist in the transport-independent
Python capability functions and do not identify an evaluation result.
Reference-based evaluation follows normal evaluation budget accounting.

Capability payloads are compact by default. Callers should request detailed
information only for a focused query. Task context and result IDs allow callers
to refer back to established information rather than repeat unchanged facts.
Rule metadata separates trusted `policy_status` (`enabled` or `disabled`) from
task `applicability` (`applicable`, `not_applicable`, or `disabled`). These
fields describe rule guidance; they are not candidate evaluation results.

`get_task_context` is the starting brief and already includes the resolved site,
required inventory and dimensional limits, applicable foundational and critical
requirements, explicitly required openings, and a concise summary of enabled
quality objectives. It intentionally does not expand every rule's full settings
or every possible architectural preference. Use `get_architectural_rules` for
specific mandatory or quality rule details, `get_opening_requirements` for
opening policy, `get_room_dimensions` for bounded room-size examples, and
`get_area_budget` for aggregate area capacity. These capabilities use the same
trusted context and do not replace or weaken its requirements.

## Capability catalogue

The current capability modules expose these operations:

| Capability | Use |
| --- | --- |
| `get_task_context` | Compact resolved task brief: site and orientation, required rooms with size limits, applicable mandatory guidance, required openings, and enabled quality objectives. Begin design from this response. |
| `get_architectural_rules` | Focused rule definitions, applicability, evaluation stage, and resolved settings. Filter by rule IDs, topics, room IDs/types, or classification when a specific threshold is needed. |
| `get_quality_preferences` | Enabled quality preferences and resolved values for selected rooms or topics. These guide functional quality; they do not alter mandatory acceptance. |
| `get_area_budget` | Required-room area demand against buildable and occupied-area capacity. Use as a necessary area check, not proof of geometric feasibility. |
| `get_room_dimensions` | Bounded rectangular examples for a required `room_id`; optional fixed dimensions, target area, extent, and compact/detailed output. Examples address that room in isolation. |
| `get_opening_requirements` | Resolved opening dimensions, role/kind compatibility, ownership and privacy constraints. Filter by roles, kinds, room types, or detail level. |
| `get_candidate_format(context, *, detail="compact")` | Accepted candidate JSON fields, types, limits and structural examples. Supports `compact` and `detailed`. |
| `analyze_partial_candidate(context, candidate_document, *, room_ids=None, room_pairs=None, topics=None, include_remaining_space=False)` | Candidate-dependent measurements and relationships without complete-plan evaluation. MCP runtime also accepts retained candidate references. |
| `get_opening_opportunities(context, candidate_document, *, role, kind=None, room_ids=(), room_pairs=(), width=None, max_segments=128)` | Bounded wall intervals and checked local opening restrictions. MCP runtime also accepts retained candidate references. |
| `get_connectivity(context, candidate_document)` | Adjacency, opening matching, navigable connections, reachability and hallway evidence. MCP runtime also accepts retained candidate references. |
| `evaluate_candidate(context, candidate_document)` | Canonical complete-candidate evaluation and compact AI feedback. MCP runtime also accepts retained candidate references. Accepted submissions consume an evaluation allowance. |
| `get_evaluation_details(context, evaluation_id, *, rule_ids=(), finding_refs=(), room_ids=(), opening_ids=(), domains=(), classification=None)` | Focused evidence from a retained result without re-evaluation. |

Candidate documents use `candidate_document` consistently. Selector inputs accept
JSON arrays and Python tuples. Unknown keyword arguments and malformed selectors
return `invalid_input` with the `invalid_input` error code. Unexpected execution
or serialization failures return `internal_error` and are logged for trusted
developers; exception details are not exposed to consumers. The catalogue's
`input_fields`, `output_fields`, and `resource_limits` describe accepted JSON
types, requiredness, defaults, selectors, and bounded resources. Only implemented
operations belong in an adapter's advertised tool list; the catalogue does not
imply that the package itself speaks MCP.

## Candidate input format

`get_candidate_format(context, *, detail="compact")` describes candidate schema version 1. The
canonical parser remains `parse_candidate_json`; this guidance does not replace
validation. A candidate object has `schema_version`, `rooms`, and `openings`.
Each room has `id`, `type`, and `polygon`, and may have `attached_to` and
`name`. Each opening has `id`, `kind`, `role`, `segment`, and `rooms`.

Room polygons are arrays of `[x, y]` points with at least four input points and
up to 4096 points per room. The first point need not be repeated to close the
polygon. Room IDs and opening IDs are unique and match
`[A-Za-z][A-Za-z0-9_-]{0,63}`. A room name is at most 120 characters. Candidate
documents are at most 2,000,000 UTF-8 bytes and contain at most 256 rooms and
2048 openings. Coordinate values must be finite, within the parser's supported
range and on the 0.01 project-unit grid.

Opening `rooms` lists one owner for an exterior opening and two distinct owners
for an interior opening. `segment` is a pair of points. The parser validates
the representation and owner count; the evaluator determines whether a segment
lies on the relevant wall and whether its kind, role, size, spacing and owners
meet trusted requirements. Attached bathroom ownership is expressed by the
room's `attached_to` field.

Compact detail returns a minimal candidate skeleton so initialization can
provide the required top-level shape without a collection of fragments.
Detailed output adds separate examples for a rectangle, an L-shaped room, an
interior connection, an exterior window, a main entrance, and an attached
bathroom relationship. These fragments illustrate JSON structure only. They
are not complete candidates and do not establish geometric or architectural
validity.

## Computational guarantees and limits

The layer reuses the V3 parser, policy resolver, rule registries, fingerprints
and geometry implementation. It reports resolved trusted configuration rather
than inventing a second policy. Area budgeting establishes only the necessary
area-capacity condition; passing it does not establish geometric feasibility.
Dimension examples establish isolated room dimensional conditions only, not
fit with neighboring rooms, the site polygon, openings or circulation. An
opening description does not promise a wall can accommodate the opening before
candidate geometry is analyzed.

Quality objectives are preferences and remain distinct from mandatory
requirements. A disabled, not-applicable or undetermined evaluator rule must
retain that status; the communication layer must not describe it as an enforced
success. Computation limits and any runtime/configuration mismatch are stated
with the affected guidance.

Two current runtime limits are surfaced in opening guidance. Opening width and
end-clearance tables resolve primarily by role (windows use the window table
and a first-owner room-type override). The configured `openings.passage` table
is included as `configured_kind_policy`, but no accepted opening role selects
it: passage-kind connections use `interior_door`, while passage-kind main
entrances and vehicle access use their role tables. Mandatory `OP-03` estimates
clearance as half the remaining length of an individual matching wall segment.
It does not measure asymmetric end distances or merge collinear wall runs. A
separate configuration mismatch exists when `max_ensuites_per_bedroom` is
greater than one: trusted requirement validation permits that setting, while
`IN-03` still rejects a second attached bathroom for one bedroom. The knowledge
capability reports this mismatch for affected contexts. No evaluation semantics
are changed by the communication layer.

## Partial candidate geometry

`analyze_partial_candidate` accepts the normal candidate JSON document or a
typed `Candidate`. Structural parsing and `validate_candidate` still apply,
including unique IDs and supported coordinate limits. Inventory equality,
required openings, and the complete evaluator are not applied. Invalid room
polygons are reported as geometry errors; they are not repaired. The response
sets `complete_plan_validity` to `not_evaluated` and reports required rooms that
are still absent.

Room results include actual polygon area and perimeter, bounding-box dimensions,
containment in the trusted buildable boundary, requested area range comparisons,
and a usable-region witness only where the existing bounded rectangle search
can establish one. Bounding dimensions are not usable dimensions for irregular
rooms. The response records a stable candidate fingerprint and distinguishes
the complete submitted room inventory from selected rooms. `room_ids` filters
reported measurements, while overlap and adjacency checks still include all
submitted rooms so selected rooms can report conflicts with unselected
neighbors. `room_pairs` selects relationship checks. The response includes
geometric distances, relative positions, dimensional deficits, and available
witnesses; these distances are not walking distances. `topics` can select
`room_measurements`,
`relationships`, `exterior_exposure`, and `remaining_space`; when omitted, the
first three are included. Shared-wall contact is geometric adjacency,
not an opening or an accessible route. Exterior wall spans are provisional
because a later room can make a currently exposed segment an interior wall.
When a trusted exposure minimum applies, the result includes the current
provisional length and shortage against that threshold. Supported room shapes
are rectilinear polygons. Invalid, nonrectilinear, out-of-boundary, overlapping,
or ownership-ambiguous geometry is identified; affected measurements are marked
unverified while unaffected rooms remain available in a partial response.
Ordinary-room usable width, garage vehicle regions in either orientation,
veranda usable regions, and hallway clearance are reported with bounded-search
and numerical-uncertainty status. Mandatory dimensional checks are distinguished
from quality preferences.

Set `include_remaining_space=True` to receive actual unoccupied polygon
components and their area, perimeter, bounds, and coordinates. Holes are
included. The component bound is 256. Remaining area and bounding rectangles do
not establish that another room can fit. Pair analysis is bounded to 16,384
relationships and selectors are bounded to 256 values.

## Opening opportunities and connectivity

`get_opening_opportunities` requires a trusted `role`; `kind` defaults to
window for `daylight` and door otherwise. Exterior roles use `room_ids` (all
submitted rooms when omitted); `connection` uses `room_pairs`. An optional
policy-enabled living-room/veranda daylight interface also uses `room_pairs`;
ordinary exterior daylight queries remain available via `room_ids`. Existing
main entrances prevent further main-entrance opportunities. Unsupported or
overlapping room geometry prevents wall analysis, and shared spans with a
third boundary owner are excluded.
An optional
`width` asks for a feasible center interval for that width. Results identify
wall segments, geometric capacity, trusted minimum and maximum width,
end-clearance setting, and assurance. Privacy or attached-bathroom rejections
appear in `excluded_pairs` with a concise reason. Output is capped by
`max_segments` (1–256).

The capability removes geometric conflicts from every submitted opening,
regardless of owner declarations, and applies trusted role/kind, privacy and
attached-bathroom restrictions. Requested widths and suggested endpoints use
the 0.01 project-unit grid. Without a requested width, a geometric capacity
range is returned when resolvable. `geometric_only` means an interval has not met local width and
end-clearance checks; `locally_suitable` means those checked local conditions
fit. Neither label means the opening has been fully evaluated. Window spacing
is explicitly unestablished without sufficient evidence, and the existing OP-03 evaluator uses half the
remaining length of an individual matching segment rather than asymmetric end
distances or merged collinear runs. Output states whether `max_segments`
truncated additional opportunities. A locally suitable interval does not prove
privacy-compliant routing, hallway clearance, or overall validity. Exterior
intervals are provisional.

`get_connectivity` keeps geometric adjacency, submitted opening declarations,
wall matching, and clearance-validated navigation separate. Its opening status
is `unmatched`, `matched_not_navigable`, or `validated_navigable`. Only the
last status is exposed as a pedestrian connection. Reachability uses the
existing clearance-aware V3 routing graph; it does not introduce another
pathfinder. Results distinguish routes established in the submitted arrangement,
rooms with no route through currently submitted openings, and destinations
undetermined because inventory or computational evidence is incomplete. The
candidate format has no completion marker, so room inventory completeness alone
does not establish permanent unreachability. Unrestricted geometric pedestrian
reachability is distinct from functional privacy-aware accessibility findings;
the latter and route evidence reuse evaluator circulation calculations.
Hallway states retain the evaluator's `pass`, `fail`, and `undetermined`
distinctions, and clearance assurance is qualified when evidence is incomplete.
Opening results include the checked OP-01 through OP-06 findings, including
privacy restrictions; openings with those local
violations are removed from the communication projection's verified route
graph. Existing route limitations remain in force.

## Complete evaluation and retained evidence

`evaluate_candidate` accepts a candidate JSON string and invokes the canonical
parser and evaluator under the supplied `TaskContext`. It returns compact
foundational, critical, and functional stage summaries, canonical validity and
`acceptance_status`, provenance, failed mandatory rule identities, counts for
blocked mandatory and unavailable quality rules, and a deterministically
ordered set of quality deficiencies. Each failed mandatory rule remains
visible. Its default feedback includes up to eight findings and an explicit
`findings_omitted` count. The complete finding list remains available through
`get_evaluation_details`. Independently unresolved mandatory rules and
evaluation errors retain their IDs, concise reasons, and evidence references.
A rule reporting `analysis_complete: false` is also identified as incomplete
when its status is `pass`.
`mandatory.blocked_or_undetermined` reports counts by stage and status.
Skipped rules and routes blocked solely by a reported missing or ambiguous
main entrance appear only in the counts for mandatory rules. `quality_deficiencies_omitted` gives the number of additional
significant quality deductions available through detailed evidence retrieval.
Retrieve individual evidence by rule ID or evaluation domain when needed.
`quality.score` and `evaluation.raw_functional_score` are the raw
functional quality score. `evaluation.final_score` is the combined score that
accounts for critical satisfaction and raw functional quality; its explicit
`final_score_semantics` value is `combined_final_score`. The `score_semantics`
field on quality is `raw_functional_quality`. These fields are distinct from
architectural acceptance, which is determined by `acceptance_status` and the
stage results. The quality projection
includes measured low-scoring rules even when they have no `Finding`; it does
not invent causes or recommend a specific geometry edit. Invalid candidates
have no official quality score when the evaluator reports that it is
unavailable. Diagnostic rule values remain separate from an official score.
Skipped or blocked stages and unavailable scores remain explicit; unavailable
scores are `null` and their availability fields say `unavailable`, never zero.
Stage summaries omit their repeated rule lists; failed foundational and critical
rules remain under `mandatory.violations`, ordered by stage and rule ID. The
`quality.categories` map summarizes measured category scores and weights, while
`quality.unavailable_rule_counts` gives compact counts by status. Detailed rule
reasons, measurements, and evidence remain available from
`get_evaluation_details`.

The initial task context includes `capability_catalogue`, the identifiers for
the capabilities exposed by the communication API. `get_task_context` includes
the essential site, room inventory, required openings, and compact requirements.
`resolved_mandatory_constraints.opening_design` groups resolved width and
end-clearance limits by compatible role, kind, and owner room types. Use
`get_opening_requirements` for focused opening policy details.
Use the listed focused knowledge capabilities for additional dimension,
rule, area, or candidate-format details.
When the official score is unavailable, exposed quality deficiencies carry
`diagnostic_only: true` and the quality projection repeats that status.
Quality rules that are blocked, undetermined, or errored are counted by status
in the default response. `quality_errors` lists evaluator errors with their
rule IDs, reasons, and detailed evidence references. Retrieve full findings,
measurements, and reasons through `get_evaluation_details`.
Only measured rules with positive effective scoring weight and fractional
weighted loss of at least 0.01 appear in `quality_deficiencies`, capped at eight;
`quality_deficiencies_omitted` identifies how many qualifying deductions were
left out of that list.
`effective_weight` is the normalized scoring weight, `fractional_weighted_loss`
is `weight * (100 - raw_score) / 100`, and `quality_points_lost` is that loss
scaled to the 0-100 score. The stable sort order is descending fractional loss,
descending score deficit, domain, then rule ID. Remaining scoring deficiencies
and optional diagnostics can be requested from `get_evaluation_details`.

Every accepted result is retained as an immutable snapshot in a process-local
least-recently-used store of 128 entries. Evidence retrieval refreshes the
snapshot's retention position. The evaluation ID is stable for the same context
and canonical candidate provenance when the canonical result is identical. A
different result under the same provenance receives a distinct execution suffix,
so an earlier snapshot is never silently replaced. Retrieval returns
`reference_status` values `unknown_evaluation`, `evaluation_expired`, or
`context_mismatch` when evidence cannot be used. The store is not persistent; a
process restart releases all results. There is no per-result release operation;
retention eviction or process shutdown makes a previously stored reference
unavailable.

`get_evaluation_details` projects only the stored result. Filters select rule
IDs, finding references, room IDs, opening IDs, domains, or `mandatory` /
`quality` classification. Quality rule details include raw score, effective
weight and contribution when the evaluator produced them. Finding references have the stable form
`rule_id/code/comma-separated-subject-ids/index` and are returned alongside
findings in the evaluation projection. If a filter matches no evidence,
`reference_status` distinguishes `unknown_selector`, `no_matching_evidence`,
`evidence_not_generated`, `unavailable_due_to_computational_limit`, and
`evidence_available`. Unknown rule, finding, room, opening, and domain selectors
are listed under `unknown_selectors`. Room and opening
filters inspect nested route records, relationship samples and geometric
witnesses while retaining only matching structured records. A finding-only
query omits unrelated rule measurements. This call never re-evaluates the
design or synthesizes evidence that was not produced originally.

## Direct Python workflow

This example uses the checked-in V3 average task and candidate fixtures. It
shows dimension guidance, partial analysis, opening opportunity selection,
complete evaluation, focused retrieval, and a separate candidate submission.
The second candidate is an L-shaped revision fixture; it receives its own
evaluation ID and provenance.

```python
from pathlib import Path

from infrastructure.ai_communication import (
    analyze_partial_candidate,
    create_task_context,
    evaluate_candidate,
    get_evaluation_details,
    get_opening_opportunities,
    get_room_dimensions,
    get_task_context,
)
from infrastructure.evaluation import load_policy_file, parse_requirements_json

root = Path("fpg-lab/workspaces/v3/experiments/t_series/t04a")
requirements = parse_requirements_json(
    (root / "fixtures/valid_no_hallway.requirements.json").read_text(encoding="utf-8")
)
policy = load_policy_file(root / "configuration.default.toml")
context = create_task_context(requirements, policy)
task_information = get_task_context(context)

room_guidance = get_room_dimensions(context, "bedroom")
partial_document = (
    '{"schema_version":1,"rooms":[{"id":"living","type":"living_room",'
    '"polygon":[[0,0],[40,0],[40,40],[0,40]]}],"openings":[]}'
)
partial = analyze_partial_candidate(context, partial_document, include_remaining_space=True)
opportunities = get_opening_opportunities(
    context,
    '{"schema_version":1,"rooms":[{"id":"living","type":"living_room",'
    '"polygon":[[0,0],[40,0],[40,40],[0,40]]},'
    '{"id":"kitchen","type":"kitchen",'
    '"polygon":[[40,0],[60,0],[60,40],[40,40]]}],"openings":[]}',
    role="connection",
    room_pairs=(("living", "kitchen"),),
    width=10,
)

candidate = (root / "fixtures/valid_no_hallway.candidate.json").read_text(encoding="utf-8")
result = evaluate_candidate(context, candidate)
feedback = result.data
details = get_evaluation_details(
    context, feedback["evaluation_id"], rule_ids=("EX-01",), room_ids=("bedroom",)
)

revised = (root / "fixtures/valid_l_shape.candidate.json").read_text(encoding="utf-8")
revised_result = evaluate_candidate(context, revised)
assert revised_result.data["evaluation_id"] != feedback["evaluation_id"]
```

Callers should inspect each response's `status` and `error` before using its
`data`. The second candidate is a separate submission, not an automatic repair
generated by the communication layer.

## Phase 3 payload sample

Compact JSON byte counts from the `requirements.average.toml` task and
`valid_no_hallway.candidate.json` fixture, comparing the V3 repository baseline
with this communication projection:

| Payload | Baseline | Phase 3 | Reduction |
| --- | ---: | ---: | ---: |
| Initialization task context plus compact candidate format | 17,446 B | 16,434 B | 5.8% |
| Default evaluation response | 19,278 B | 2,960 B | 84.6% |
| Repeated candidate input (document vs. experiment reference) | 1,545 B | 90 B | 94.2% |

These are deterministic serialized payload sizes, not model token counts. The
evaluation comparison uses the same canonical fixture and evaluator result;
candidate references still perform an evaluation and consume its normal budget.

## Extension rules

Add a capability only when it supplies a useful, independently named operation.
Use the common response envelope, stable capability ID, context ID, omission
rules, units and operation statuses. Keep payloads capability-specific and
bounded. Keep trusted inputs in `TaskContext`; do not accept AI-provided policy
or criteria. Return JSON-safe DTO values and state computational limits.

When describing rules, cover the existing mandatory and quality registries and
review descriptions against runtime evaluator behavior. Resolve numerical
thresholds from the trusted context instead of repeating configured numbers in
static prose. Add metadata for new evaluator rules or clearly record why a rule
is not exposed. Add a focused runnable check for nontrivial behavior and update
this document when a public contract changes. Increment the communication
schema version only for a deliberate incompatible serialized contract change.

The optional stdio adapter and experiment persistence layer are described in
[V3 MCP design experiments](mcp-experiments.md); they expose this public
catalogue without changing its transport-independent contracts.
