# V3 AI Communication Layer

The AI Communication Layer is a transport-independent interface for providing
trusted task facts and bounded architectural computations to external AI
consumers. It lives in `infrastructure/ai_communication` and depends on the V3
evaluation infrastructure. Evaluation does not depend on this package. The
layer does not generate designs, evaluate submitted candidates, or implement a
network transport. An eventual MCP adapter should call this public capability
interface rather than individual evaluators.

This is a logical interface boundary, not a security boundary. The in-process
Python package does not isolate callers or defend against hostile code running
in the same process. The trusted host is responsible for constructing the
context and controlling which callers receive it. Sandboxing and physical
security isolation are outside this phase.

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
`undetermined`, `not_applicable`, `blocked`, and `disabled`. In particular, a
successful operation can report an architecturally invalid candidate in a
future candidate evaluation capability. This phase does not provide that
capability.

Public payloads use project units (10 units per metre; areas in square project
units), coordinates increasing rightward in X and from front toward back in Y,
and the 0.01 project-unit coordinate grid where coordinates are accepted.
Unavailable measurements are represented as absent or unavailable, never as
zero. Serialization rejects non-finite numbers and unsupported Python objects.
Data is returned as deliberately limited dictionaries and lists, not evaluator
domain objects, Shapely geometries or mapping proxies. IDs preserve existing
room and rule terminology.

Candidate input has no caller-supplied candidate ID. For evaluation/result
association, the existing `Provenance` identifies the candidate with
`candidate_fingerprint` and records `evaluator_version`,
`requirements_fingerprint`, and `policy_fingerprint`. The communication context
adds `context_id` for the exact trusted task snapshot. V3 has no persistent
evaluation ID or evaluation history; consumers should associate a result by
these provenance values and must not infer a durable evaluation ID.

Capability payloads are compact by default. Callers should request detailed
information only for a focused query. Task context and result IDs allow callers
to refer back to established information rather than repeat unchanged facts.
Rule metadata separates trusted `policy_status` (`enabled` or `disabled`) from
task `applicability` (`applicable`, `not_applicable`, or `disabled`). These
fields describe rule guidance; they are not candidate evaluation results.

## Capability catalogue

The current capability modules expose these operations:

| Capability | Use |
| --- | --- |
| `get_task_context` | Essential site, required room inventory, mandatory requirements and quality objective summary. |
| `get_architectural_rules` | Focused mandatory or quality rule guidance filtered by rule or architectural selector. |
| `get_quality_preferences` | Resolved quality preferences applicable to selected rooms or topics. |
| `get_area_budget` | Requested-room area demand against actual buildable and occupied-area capacity. |
| `get_room_dimensions` | Bounded rectangular dimension assistance for a required room. |
| `get_opening_requirements` | Resolved opening requirements and applicable trusted exceptions. |
| `get_candidate_format(context, *, detail="compact")` | Accepted candidate JSON fields, types, limits and structural examples. Supports `compact` and `detailed`. |

Only implemented operations belong in an adapter's advertised tool list. The
catalogue is ordinary package data; it does not imply that the package itself
speaks MCP.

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

The operation returns separate fragments for a rectangle, an L-shaped room, an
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
