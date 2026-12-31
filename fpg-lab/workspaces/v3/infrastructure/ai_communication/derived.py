"""Compact area and isolated-room dimension calculations for V3 tasks."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from collections.abc import Mapping

from ..evaluation.domain import RoomType
from .context import TaskContext
from .contracts import AreaBudgetData, CommunicationError, OperationStatus, Response, RoomDimensionsData


AREA_CAPABILITY = "get_area_budget"
DIMENSION_CAPABILITY = "get_room_dimensions"
_MAX_TARGETS = 8
_MAX_EXAMPLES = 8


def _decimal(value, field: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite positive number")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} must be a finite positive number") from None
    if not number.is_finite() or number <= 0:
        raise ValueError(f"{field} must be a finite positive number")
    return number


def _polygon_area(requirements) -> Decimal:
    vertices = requirements.buildable.vertices
    doubled = sum(
        point.x * vertices[(index + 1) % len(vertices)].y
        - vertices[(index + 1) % len(vertices)].x * point.y
        for index, point in enumerate(vertices)
    )
    return abs(doubled) / 2


def get_area_budget(context: TaskContext, *, targets=()) -> Response[AreaBudgetData]:
    """Return area demand and the necessary area-capacity condition only."""
    if isinstance(targets, (str, bytes)):
        return Response(AREA_CAPABILITY, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", "targets must be a sequence of numbers", ("targets",)))
    try:
        requested_targets = []
        for value in targets:
            if len(requested_targets) >= _MAX_TARGETS:
                return Response(
                    AREA_CAPABILITY, context.id, OperationStatus.RESOURCE_LIMIT,
                    error=CommunicationError(
                        "target_limit", f"targets may contain at most {_MAX_TARGETS} values", ("targets",)
                    ),
                )
            requested_targets.append(_decimal(value, "targets"))
    except (TypeError, ValueError) as exc:
        return Response(AREA_CAPABILITY, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", str(exc), ("targets",)))

    size_policy = context.policy.data["room_sizes"]
    grouped: dict[str, dict] = {}
    minimum = Decimal(0)
    maximum = Decimal(0)
    for room in context.requirements.rooms:
        bounds = size_policy[room.type.value][room.size]
        bucket = grouped.setdefault(room.type.value, {
            "room_ids": [], "count": 0, "size_categories": [],
            "minimum_area": Decimal(0), "maximum_area": Decimal(0),
        })
        bucket["room_ids"].append(room.id)
        bucket["count"] += 1
        if room.size not in bucket["size_categories"]:
            bucket["size_categories"].append(room.size)
        bucket["minimum_area"] += bounds["min_area"]
        bucket["maximum_area"] += bounds["max_area"]
        minimum += bounds["min_area"]
        maximum += bounds["max_area"]

    buildable_area = _polygon_area(context.requirements)
    configured_cap = context.requirements.max_occupied_area
    available = min(buildable_area, configured_cap) if configured_cap is not None else buildable_area
    remaining = available - minimum
    data = {
        "units": {"area": "project_units^2", "length": "project_units"},
        "scope": "required rooms only; auxiliary hallway area is excluded",
        "buildable_area": buildable_area,
        "configured_max_occupied_area": configured_cap,
        "effective_max_occupied_area": available,
        "aggregate_minimum_room_area": minimum,
        "aggregate_maximum_room_area": maximum,
        "by_room_type": [
            {**group, "room_type": room_type}
            for room_type, group in sorted(grouped.items())
        ],
        "minimum_demand_share_of_available_capacity": minimum / available if available else None,
        "remaining_capacity_after_minimum_demand": remaining,
        "necessary_area_condition": "satisfied" if minimum <= available else "infeasible",
        "geometric_feasibility": "not_established",
        "assumptions": [
            "The boundary area is the exact polygon area; its bounding rectangle is not treated as buildable.",
            "The maximum occupied area, when configured, is capped by buildable area.",
            "Aggregate minimum-area fit is necessary and does not establish room packing, adjacency, openings, or circulation feasibility.",
        ],
    }
    if configured_cap is None:
        del data["configured_max_occupied_area"]
    if requested_targets:
        data["intermediate_area_targets"] = [
            {"target_area": target, "remaining_capacity": available - target}
            for target in requested_targets
        ]
    return Response(AREA_CAPABILITY, context.id, OperationStatus.OK, data)


def _parse_extent(value) -> tuple[Decimal | None, Decimal | None]:
    if value is None:
        return None, None
    if isinstance(value, Mapping):
        if set(value) - {"width", "length"} or not value:
            raise ValueError("max_extent must contain only width and/or length")
        width = _decimal(value["width"], "max_extent.width") if "width" in value else None
        length = _decimal(value["length"], "max_extent.length") if "length" in value else None
    elif isinstance(value, (tuple, list)) and len(value) == 2:
        width = _decimal(value[0], "max_extent.width")
        length = _decimal(value[1], "max_extent.length")
    else:
        raise ValueError("max_extent must be a (width, length) pair or a width/length mapping")
    return width, length


def _ceil_grid(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def _floor_grid(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _dimension_minima(room_type: RoomType, config: Mapping) -> tuple[Decimal, Decimal, bool]:
    """Return W/L lower bounds and whether the pair may be rotated."""
    if room_type == RoomType.GARAGE:
        return (_decimal(config.get("min_usable_width") or "0.01", "min_usable_width"),
                _decimal(config.get("min_usable_length") or "0.01", "min_usable_length"), True)
    if room_type == RoomType.VERANDA:
        return (_decimal(config.get("min_usable_breadth") or "0.01", "min_usable_breadth"),
                _decimal(config.get("min_usable_depth") or "0.01", "min_usable_depth"), False)
    minimum = _decimal(config.get("min_usable_width") or "0.01", "min_usable_width")
    return minimum, minimum, False


def get_room_dimensions(
    context: TaskContext,
    room_id: str,
    *,
    fixed_width=None,
    fixed_length=None,
    target_area=None,
    max_extent=None,
    detail: str = "compact",
) -> Response[RoomDimensionsData]:
    """Suggest bounded rectangular pairs satisfying isolated-room dimensions."""
    try:
        if not isinstance(room_id, str) or not room_id:
            raise ValueError("room_id must identify a required room")
        if not isinstance(detail, str) or detail not in {"compact", "detailed"}:
            raise ValueError("detail must be 'compact' or 'detailed'")
        requirements = {room.id: room for room in context.requirements.rooms}
        room = requirements.get(room_id)
        if room is None:
            raise ValueError("room_id does not identify a required room in this task")
        width = _decimal(fixed_width, "fixed_width") if fixed_width is not None else None
        length = _decimal(fixed_length, "fixed_length") if fixed_length is not None else None
        target = _decimal(target_area, "target_area") if target_area is not None else None
        grid = _decimal(context.policy.data["numeric"]["coordinate_step"], "coordinate_step")
        if width is not None and width % grid:
            raise ValueError(f"fixed_width must align to the {grid} project-unit coordinate grid")
        if length is not None and length % grid:
            raise ValueError(f"fixed_length must align to the {grid} project-unit coordinate grid")
        max_width, max_length = _parse_extent(max_extent)
        if width is not None and max_width is not None and width > max_width:
            raise ValueError("fixed_width exceeds max_extent.width")
        if length is not None and max_length is not None and length > max_length:
            raise ValueError("fixed_length exceeds max_extent.length")
        if target is not None:
            target_bounds = context.policy.data["room_sizes"][room.type.value][room.size]
            if not (_decimal(target_bounds["min_area"], "min_area") <= target
                    <= _decimal(target_bounds["max_area"], "max_area")):
                raise ValueError("target_area must be within this room's trusted area range")
        if width is not None and length is not None and target is not None:
            raise ValueError("target_area cannot be combined with both fixed dimensions")
    except (KeyError, TypeError, ValueError) as exc:
        message = str(exc)
        field = next((name for name in (
            "room_id", "detail", "fixed_width", "fixed_length", "target_area", "max_extent",
        ) if message.startswith(name)), None)
        return Response(DIMENSION_CAPABILITY, context.id, OperationStatus.INVALID_INPUT,
                        error=CommunicationError("invalid_input", message, (field,) if field else ()))

    policy = context.policy.data
    config = policy["room_sizes"][room.type.value]
    bounds = config[room.size]
    min_width, min_length, rotatable = _dimension_minima(room.type, config)
    step = _decimal(policy["numeric"]["coordinate_step"], "coordinate_step")
    min_area, max_area = _decimal(bounds["min_area"], "min_area"), _decimal(bounds["max_area"], "max_area")
    goals = [target] if target is not None else [min_area, (min_area + max_area) / 2, max_area]
    orientations = ((min_width, min_length), (min_length, min_width)) if rotatable else ((min_width, min_length),)
    examples: set[tuple[Decimal, Decimal, Decimal]] = set()
    feasible_orientation = False
    for required_w, required_l in orientations:
        low_w = max(_ceil_grid(required_w, step), width or Decimal(0))
        low_l = max(_ceil_grid(required_l, step), length or Decimal(0))
        high_w = min(max_width or max_area / max(low_l, step), max_area / max(low_l, step))
        high_l = min(max_length or max_area / max(low_w, step), max_area / max(low_w, step))
        if width is not None:
            low_w = high_w = width
        if length is not None:
            low_l = high_l = length
        low_w, low_l = _ceil_grid(low_w, step), _ceil_grid(low_l, step)
        high_w, high_l = _floor_grid(high_w, step), _floor_grid(high_l, step)
        if low_w > high_w or low_l > high_l:
            continue
        if high_w * high_l < min_area or low_w * low_l > max_area:
            continue
        feasible_orientation = True
        if width is not None and length is not None:
            candidates = [(width, length)]
        elif width is not None:
            candidates = [(width, max(low_l, _ceil_grid(goal / width, step))) for goal in goals]
            candidates.extend((width, max(low_l, _ceil_grid(min_area / width, step))) for _ in goals)
            candidates.append((width, _floor_grid(max_area / width, step)))
        elif length is not None:
            candidates = [(max(low_w, _ceil_grid(goal / length, step)), length) for goal in goals]
            candidates.extend((max(low_w, _ceil_grid(min_area / length, step)), length) for _ in goals)
            candidates.append((_floor_grid(max_area / length, step), length))
        else:
            probes = {low_w, high_w}
            for goal in goals:
                root = _ceil_grid(goal.sqrt(), step)
                probes.update((max(low_w, min(high_w, root)),
                               max(low_w, min(high_w, _ceil_grid(goal / high_l, step))),
                               max(low_w, min(high_w, _floor_grid(goal / low_l, step)))))
            candidates = [(probe_w, max(low_l, _ceil_grid(goal / probe_w, step)))
                          for probe_w in probes for goal in goals]
            candidates.extend((probe_w, max(low_l, _ceil_grid(min_area / probe_w, step))) for probe_w in probes)
            candidates.extend((probe_w, _floor_grid(max_area / probe_w, step)) for probe_w in probes)
        for candidate_w, candidate_l in candidates:
            if not low_w <= candidate_w <= high_w or not low_l <= candidate_l <= high_l:
                continue
            area = candidate_w * candidate_l
            if min_area <= area <= max_area:
                examples.add((candidate_w, candidate_l, area))
    ordered = sorted(examples, key=lambda item: (abs(item[2] - (target or (min_area + max_area) / 2)), item[2], item[0], item[1]))[:_MAX_EXAMPLES]
    data = {
        "room_id": room.id,
        "room_type": room.type.value,
        "size_category": room.size,
        "units": {"length": "project_units", "area": "project_units^2"},
        "trusted_area_range": {"minimum": min_area, "maximum": max_area},
        "applicable_dimension_requirements": {
            "minimum_width": min_width if min_width else None,
            "minimum_length": min_length if room.type == RoomType.GARAGE else None,
            "minimum_depth": min_length if room.type == RoomType.VERANDA else None,
            "minimum_breadth": min_width if room.type == RoomType.VERANDA else None,
            "garage_orientation_may_rotate": rotatable,
        },
        "valid_rectangular_combinations": [
            {"width": w, "length": h, "area": area} for w, h, area in ordered
        ],
        "target_area_semantics": "target_area is a preference; coordinate-grid rounding may prevent an exact match",
        "general_requirements": "A room need not be rectangular; these pairs only satisfy isolated-room area and configured usable-dimension conditions.",
        "limitations": [
            "These dimensions do not establish compatibility with the site boundary, neighboring rooms, openings, exterior exposure, or circulation.",
            "For nonrectangular rooms, the evaluator checks contained usable regions rather than the room bounding box.",
        ],
    }
    if detail == "detailed":
        preferred = policy["scoring"]["rules"]["SI-01"].get("preferred_area_bands", {}).get(f"{room.type.value}_{room.size}")
        if preferred is not None:
            data["optional_quality_preference"] = {"area_range": preferred, "classification": "quality preference; not mandatory"}
    if target is not None:
        data["target_area_differences"] = [{"area": area, "difference": area - target}
                                           for _, _, area in ordered]
    if ordered:
        return Response(DIMENSION_CAPABILITY, context.id, OperationStatus.OK, data)
    data["search_result"] = ("infeasible_under_checked_constraints" if not feasible_orientation
                             else "bounded_search_no_example")
    reason = ("No dimension combination satisfies the checked constraints." if not feasible_orientation
              else "No representative example was found by the bounded dimension search.")
    return Response(DIMENSION_CAPABILITY, context.id, OperationStatus.UNAVAILABLE, data, (reason,))
