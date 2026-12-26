# Floor Plan Preprocessing

> **Consumer documentation.** Package-wide conventions, execution envelopes, units, and versioning are in the [consumer guide](../API_GUIDE.md); shared domain contracts are in [shared contracts](shared_contracts.md). Implementation rationale is maintained in the internal architecture and feature notes. Examples that reference `example_*` values use the [reusable example fixtures](../API_GUIDE.md#reusable-example-fixtures).

## Purpose

Converts client room choices and reference rules into a validated
`FloorPlanGenerationSpec`, exact centered candidate grid, and allowed hallway-room
count. Use it to turn permissive client-facing values into canonical typed generation
inputs.

## Public API

```python
from fpg_core.floor_plan_preprocessing import prepare_generation_input

prepare_generation_input(
    input: PreprocessingInput,
    *, include_details: bool = False,
) -> PreprocessingExecution
```

The feature root also exports all request/config/result dataclasses, enums,
`canonical_aspect_ratio(value, rules, *, tolerance=1e-6) -> float | None`, the base
`FloorPlanPreprocessingError`, stage-specific subclasses, and error/stage enums.
`PreprocessingPolicy` and `PreprocessingReferenceData` are compatibility aliases for
`PreprocessingConfig`; `CandidateSearchSpaceSelection` aliases
`CandidateGridSelection`.

## Inputs

- `PreprocessingInput(request, config)` is required.
- `PreprocessingRequest(FloorLimits(max_width, max_length), aspect_ratio, rooms)`.
  Limits and ratios must be positive finite numbers. `aspect_ratio` accepts a finite
  number, numeric string, configured label such as `"4:5"`, or ratio text.
- Each `RequestedRoom(room_type, id=None, name=None, requested_size=None)` requires a
  `RoomType`. Missing IDs/names/sizes are normalized from configuration. IDs must end
  unique after normalization.
- `PreprocessingConfig` required fields are room-count rules, supported ratios, room
  sizes, room relations, mandatory room types, floor/hallway area buffers,
  `max_hallway_room_count`, hallway minimum width, even candidate grid spacing,
  default size, and maximum aspect residual. Optional defaults are
  `min_aspect_ratio=0.5`, `max_aspect_ratio=2.0`, majority size selection, hallway
  exclusion from size normalization, and attached-bathroom policy `REJECT`.

## Configuration

- `RoomCountRule`: minimum/maximum count and whether clients may request the type.
- `AspectRatioRule`: accepted label and canonical width/length value.
- `RoomSizeReference`: per-type/size width and area limits.
- `RoomRelationReference`: type-level targets, `AND`/`OR`, `HARD`/`SOFT`, and whether
  missing targets invalidate preparation.
- `mandatory_room_types` inserts/validates required types.
- `floor_area_buffer` and `hallway_area_buffer` add square project units to legacy sizing.
- Optional `required_area_buffer` (default `None`) enables count-independent floor
  allocation: add it to both total non-hallway area bounds and add `floor_area_buffer`
  only to the upper bound. In this mode `hallway_area_buffer` remains the individual
  hallway minimum area, not a per-candidate floor allocation.
- `max_hallway_room_count` creates that many potential hallway specs; minimum is
  always one. `hallway_min_width` sets their width constraint and must be at least 10 project units.
- `candidate_search_grid_spacing` sets the uniform candidate grid interval; it must
  be an even integer at least 1 and fit at least two intervals on both floor axes.
- `max_aspect_residual_units` limits floor dimension residual from the requested
  aspect; `min_aspect_ratio`/`max_aspect_ratio` bound accepted ratios.
- `excess_attached_bathrooms` either rejects or removes bathrooms beyond bedroom
  count. Only `MAJORITY` is currently supported for `room_size_strategy`.

## Recommended values

Use the package defaults for optional policy fields unless product rules require a
change. Room sizes, buffers, count rules, grid spacing, and supported ratios are
project reference data; the code provides no universal values. Choose spacing that
is even and leaves enough interior nodes for every possible room.

## Outputs

`PreprocessingExecution` is
`FeatureExecution[PreparedGenerationInput, PreprocessingReport]`. The result contains
`generation_spec`, `candidate_grid`, and `hallway_room_count_range`. Its
`generation_spec_for_candidate(candidate)` validates grid/room identity and returns a
spec containing exactly the selected hallway rooms. In `include_details=True`, `details` records
normalizations, room/relation decisions, size choice, floor/grid selection, hallway
range, defaults, and warnings. Metadata contains mode and duration.

## Errors / failure conditions

Expected failures raise `FloorPlanPreprocessingError` subclasses. Inspect `.stage`,
`.code`, `.message`, and immutable `.details`. Failures include invalid input/reference
data, forbidden/count-invalid rooms, duplicate IDs, excess attached bathrooms,
missing sizes/relations, insufficient floor limits, excessive aspect residual, or an
invalid output grid. A non-`include_details` mode raises `TypeError`.

## Usage example

```python
from fpg_core.domain import RoomType
from fpg_core.floor_plan_preprocessing import (
    AspectRatioRule,
    FloorLimits,
    PreprocessingConfig,
    PreprocessingRequest,
    RequestedRoom,
    RoomCountRule,
    RoomSizeReference,
    prepare_generation_input,
)

preprocessing_config = PreprocessingConfig(
    room_count_rules=(RoomCountRule(RoomType.LIVING_ROOM, 1, 1),),
    supported_aspect_ratios=(AspectRatioRule("4:5", 0.8),),
    room_sizes=(
        RoomSizeReference(
            RoomType.LIVING_ROOM,
            "medium",
            10,
            30,
            100,
            500,
        ),
    ),
    room_relations=(),
    mandatory_room_types=(RoomType.LIVING_ROOM,),
    floor_area_buffer=1,
    hallway_area_buffer=1,
    max_hallway_room_count=1,
    hallway_min_width=10,
    candidate_search_grid_spacing=2,
    default_room_size="medium",
    max_aspect_residual_units=10,
)

execution = prepare_generation_input(
    PreprocessingRequest(
            floor_limits=FloorLimits(120, 90),
            aspect_ratio="4:5",
            rooms=(RequestedRoom(RoomType.LIVING_ROOM, requested_size="medium"),),
    ),
    config=preprocessing_config,
    include_details=True,
)
prepared = execution.result
```

## Important behavioral notes

The result template contains every possible hallway room, not a selected subset.
Compatibility `candidate_search_space` properties are derived views; the exact
`ResolvedCandidateGrid` is authoritative. The operation does not invoke search or a
solver.


## Warnings / diagnostics

Warnings are `include_details=True`-only data in `PreprocessingReport.warnings: tuple[str, ...]`. The same report also records applied defaults, normalization records, room/relation decisions, floor selection, candidate-grid selection, and hallway-count selection. Consumers must not depend on `execution.details` or warning strings being present in ``include_details=False``. Expected invalid requests still raise typed preprocessing exceptions rather than being downgraded to warnings.

## Public Export Inventory

### `fpg_core.floor_plan_preprocessing` exports (43)

| Export | Kind | Exact contract/value | Coverage |
|---|---|---|---|
| `AspectRatioRule` | `label`, `canonical_value` |
| `BusinessRuleError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `CandidateGridSelection` | `floor_width`, `floor_length`, `grid` |
| `CandidateSearchSpaceSelection` | dataclass/contract | `(floor_width: 'int', floor_length: 'int', grid: 'ResolvedCandidateGrid') -> None` | `include_details=True` explanation of the grid prepared for downstream features. |
| `ContextValidationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `ExcessAttachedBathroomPolicy` | `REMOVE`, `REJECT` |
| `FloorLimits` | `max_width`, `max_length` |
| `FloorPlanPreprocessingError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Base class for expected preprocessing failures. |
| `FloorPreparationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `FloorSelection` | `requested_width`, `requested_length`, `normalized_max_width`, `normalized_max_length`, `selected_width`, `selected_length`, `requested_aspect_ratio`, `selected_aspect_ratio`, `aspect_residual_units`, `minimum_required_area`, `maximum_target_area`, `unused_limit_area` |
| `InputValidationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `NormalizationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `NormalizationRecord` | `field`, `original`, `normalized` |
| `OutputValidationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `PreprocessingConfig` | `room_count_rules`, `supported_aspect_ratios`, `room_sizes`, `room_relations`, `mandatory_room_types`, `floor_area_buffer`, `hallway_area_buffer`, `max_hallway_room_count`, `hallway_min_width`, `candidate_search_grid_spacing`, `default_room_size`, `max_aspect_residual_units`, `min_aspect_ratio`, `max_aspect_ratio`, `room_size_strategy`, `size_normalization_exclusions`, `excess_attached_bathrooms`, `required_area_buffer`, `hallway_max_width`, `garage_minimum_length` |
| `PreprocessingErrorCode` | `INVALID_INPUT`, `INVALID_ASPECT_RATIO`, `INVALID_ROOM_COUNT`, `FORBIDDEN_ROOM_TYPE`, `DUPLICATE_ROOM_ID`, `ATTACHED_BATHROOM_COUNT_EXCEEDS_BEDROOMS`, `NORMALIZATION_FAILED`, `INVALID_REFERENCE_DATA`, `MISSING_ROOM_REFERENCE`, `INVALID_ROOM_RELATION`, `FLOOR_LIMITS_INSUFFICIENT`, `INVALID_PREPARED_CONTEXT`, `INVALID_PREPROCESSING_OUTPUT` |
| `PreprocessingExecution` | constant/type alias | `_GenericAlias instance` | Documented in the corresponding feature/shared section. |
| `PreprocessingInput` | dataclass/contract | `(request: 'PreprocessingRequest', config: 'PreprocessingConfig') -> None` | PreprocessingInput(request: 'PreprocessingRequest', config: 'PreprocessingConfig') |
| `PreprocessingPolicy` | dataclass/contract | `(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) -> None` | PreprocessingConfig(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) |
| `PreprocessingReferenceData` | dataclass/contract | `(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) -> None` | PreprocessingConfig(room_count_rules: 'tuple[RoomCountRule, ...]', supported_aspect_ratios: 'tuple[AspectRatioRule, ...]', room_sizes: 'tuple[RoomSizeReference, ...]', room_relations: 'tuple[RoomRelationReference, ...]', mandatory_room_types: 'tuple[RoomType, ...]', floor_area_buffer: 'float', hallway_area_buffer: 'float', max_hallway_room_count: 'int', hallway_min_width: 'float', candidate_search_grid_spacing: 'int', default_room_size: 'str', max_aspect_residual_units: 'float', min_aspect_ratio: 'float' = 0.5, max_aspect_ratio: 'float' = 2.0, room_size_strategy: 'RoomSizeSelectionStrategy' = <RoomSizeSelectionStrategy.MAJORITY: 'majority'>, size_normalization_exclusions: 'tuple[RoomType, ...]' = (<RoomType.HALLWAY: 'hallway'>,), excess_attached_bathrooms: 'ExcessAttachedBathroomPolicy' = <ExcessAttachedBathroomPolicy.REJECT: 'reject'>) |
| `PreprocessingReport` | `normalizations`, `room_decisions`, `relation_decisions`, `selected_room_size`, `floor_selection`, `candidate_search_space_selection`, `hallway_room_count_range`, `applied_defaults`, `warnings` |
| `PreprocessingRequest` | `floor_limits`, `aspect_ratio`, `rooms` |
| `PreprocessingStage` | `INPUT_VALIDATION`, `NORMALIZATION`, `REFERENCE_DATA`, `BUSINESS_RULES`, `ROOM_PREPARATION`, `RELATION_PREPARATION`, `FLOOR_PREPARATION`, `CONTEXT_VALIDATION`, `OUTPUT_VALIDATION` |
| `PreparedGenerationInput` | `generation_spec`, `candidate_grid`, `hallway_room_count_range` |
| `ReferenceDataError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `RelationDecision` | `source_room_type`, `action`, `detail` |
| `RelationPreparationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `RequestedRoom` | `room_type`, `id`, `name`, `requested_size` |
| `RoomCountRule` | `room_type`, `minimum`, `maximum`, `client_selectable` |
| `RoomDecision` | `room_id`, `room_type`, `action`, `reason` |
| `RoomPreparationError` | exception | `(message: 'str', *, code: 'PreprocessingErrorCode \| None' = None, details: 'Mapping[str, Any] \| None' = None) -> 'None'` | Documented in the corresponding feature/shared section. |
| `RoomRelationReference` | `source_room_type`, `target_room_types`, `match_policy`, `strength`, `required` |
| `RoomSizeReference` | `room_type`, `size`, `min_width`, `max_width`, `min_area`, `max_area` |
| `RoomSizeSelectionStrategy` | `MAJORITY` |
| `canonical_aspect_ratio` | `value`, `rules`, `tolerance` |
| `prepare_generation_input` | `request`, `config`, `include_details` |

## API Compatibility

This document targets the current repository source tree, including entries listed as `Unreleased` in `CHANGELOG.md`. Package-wide release/version rules and the current metadata state are documented in [API_GUIDE.md](../API_GUIDE.md#api-versioning-and-compatibility).

| Export | Contract |
|---|---|
| `compile_generation_sizing` | `payload`, `local` |
| `compile_sizing` | `sizing` |
| `calculate_coverage` | `spec`, `settings` |
| `default_preprocessing_config` | no arguments |
| `decode_preprocessing_config` | `document` |
| `REGULAR_ROOMS` | Public export; see its feature contract above. |
| `SIZE_CATEGORIES` | Public export; see its feature contract above. |
| `SPECIAL_DIMENSIONS` | Public export; see its feature contract above. |
| `SIZING_VERSION` | Public export; see its feature contract above. |
