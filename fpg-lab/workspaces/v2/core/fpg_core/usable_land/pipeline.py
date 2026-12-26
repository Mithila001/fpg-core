from __future__ import annotations

import math
from time import perf_counter

from shapely.geometry import Polygon as ShapelyPolygon

from ..domain import (
    BuildableSpaceErrorCode,
    ExecutionMetadata,
    FeatureExecution,
    UsableLand,
)
from .contracts import (
    UsableLandDetails,
    UsableLandRequest,
    UsableLandResult,
    UsableLandStatus,
)
from .config import UsableLandConfig
from .exceptions import (
    UsableLandConfigurationError,
    UsableLandError,
    UsableLandExecutionError,
    UsableLandInputError,
)
from .geometry import geometry_tolerance
from .search import find_best_local_rectangle
from .transform import build_road_aligned_transform


def find_usable_land(
    request: UsableLandRequest,
    *,
    config: UsableLandConfig,
    include_details: bool = False,
) -> FeatureExecution[UsableLandResult, UsableLandDetails]:
    """Find the best road-aligned rectangle inside buildable land."""

    if not isinstance(request, UsableLandRequest):
        raise UsableLandInputError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "request must be a UsableLandRequest instance.",
        )
    if not isinstance(config, UsableLandConfig):
        raise UsableLandConfigurationError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "config must be a UsableLandConfig instance.",
        )
    if not isinstance(include_details, bool):
        raise UsableLandInputError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "include_details must be a boolean.",
        )

    started_at = perf_counter()
    try:
        transform = build_road_aligned_transform(request.land)
        local_buildable = transform.to_local_polygon(
            request.buildable_land.boundary
        )
        try:
            candidate, evaluated = find_best_local_rectangle(
                local_buildable,
                config,
            )
        except UsableLandError as exc:
            if exc.code is not BuildableSpaceErrorCode.NO_USABLE_LAND_FOUND:
                raise
            return FeatureExecution(
                result=UsableLandResult(
                    usable_land=None,
                    status=UsableLandStatus.NO_USABLE_LAND,
                    outcome_message=str(exc),
                ),
                details=None,
                metadata=ExecutionMetadata(
                    include_details=include_details,
                    duration_seconds=perf_counter() - started_at,
                ),
            )

        tolerance = geometry_tolerance(local_buildable.points)
        buildable_shape = ShapelyPolygon(
            [(point.x, point.y) for point in local_buildable.points]
        )
        candidate_shape = ShapelyPolygon(
            [(point.x, point.y) for point in candidate.polygon.points]
        )
        if (
            not candidate_shape.is_valid
            or candidate_shape.area <= 0
            or not buildable_shape.buffer(tolerance).covers(candidate_shape)
            or not math.isclose(
                candidate_shape.area,
                candidate.area,
                rel_tol=1e-9,
                abs_tol=tolerance,
            )
        ):
            raise UsableLandExecutionError(
                BuildableSpaceErrorCode.USABLE_LAND_CALCULATION_FAILED,
                "The selected usable rectangle failed final geometry validation.",
            )

        world_boundary = transform.to_world_polygon(candidate.polygon)
        if any(
            not math.isfinite(point.x) or not math.isfinite(point.y)
            for point in world_boundary.points
        ):
            raise UsableLandExecutionError(
                BuildableSpaceErrorCode.USABLE_LAND_CALCULATION_FAILED,
                "The selected usable rectangle has non-finite coordinates.",
            )

        result = UsableLand(
            boundary=world_boundary,
            width=candidate.width,
            length=candidate.length,
            area=candidate.area,
            floor_width_alignment=candidate.alignment,
            entry_road_edge_index=usable_input.land.main_entry_road.boundary_edge_index,
        )
        details = (
            UsableLandDetails(
                evaluated_rectangle_pairs=evaluated,
                local_buildable_boundary=local_buildable,
                selected_local_boundary=candidate.polygon,
                transform_origin=transform.origin,
                transform_x_axis=transform.x_axis,
                transform_y_axis=transform.y_axis,
            )
            if include_details
            else None
        )
        return FeatureExecution(
            result=UsableLandResult(result, UsableLandStatus.COMPLETED),
            details=details,
            metadata=ExecutionMetadata(
                include_details=include_details,
                duration_seconds=perf_counter() - started_at,
            ),
        )
    except UsableLandError:
        raise
    except (ArithmeticError, StopIteration, ValueError) as exc:
        wrapped = UsableLandExecutionError(
            BuildableSpaceErrorCode.USABLE_LAND_CALCULATION_FAILED,
            "Usable-land geometry calculation failed.",
        )
        raise wrapped from exc


__all__ = ["find_usable_land"]
