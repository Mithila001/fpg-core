from __future__ import annotations

import math
from time import perf_counter

from shapely.geometry import Polygon as ShapelyPolygon

from ..domain import (
    BuildableLand,
    BuildableSpaceErrorCode,
    ExecutionMetadata,
    FeatureExecution,
    Polygon,
)
from .classification import classify_edges
from .config import BuildableLandConfig
from .contracts import (
    BuildableLandDetails,
    BuildableLandRequest,
    BuildableLandResult,
    BuildableLandStatus,
)
from .exceptions import (
    BuildableLandConfigurationError,
    BuildableLandError,
    BuildableLandExecutionError,
    BuildableLandInputError,
)
from .geometry import (
    clip_half_plane,
    dot,
    geometry_tolerance,
    polygon_area,
    unit_inward_normal,
)
from .setbacks import resolve_setbacks
from .validation import normalize_land_request


def _execution(
    land,
    buildable_land,
    classifications,
    *,
    include_details: bool,
    started_at: float,
    status: BuildableLandStatus = BuildableLandStatus.COMPLETED,
    outcome_message: str | None = None,
) -> FeatureExecution[BuildableLandResult, BuildableLandDetails]:
    return FeatureExecution(
        result=BuildableLandResult(
            buildable_land, land, status=status, outcome_message=outcome_message
        ),
        details=BuildableLandDetails(classifications) if include_details else None,
        metadata=ExecutionMetadata(
            include_details=include_details,
            duration_seconds=perf_counter() - started_at,
        ),
    )


def calculate_buildable_land(
    request: BuildableLandRequest,
    *,
    config: BuildableLandConfig,
    include_details: bool = False,
) -> FeatureExecution[BuildableLandResult, BuildableLandDetails]:
    """Validate a land request, apply setbacks, and calculate buildable land."""

    if not isinstance(request, BuildableLandRequest):
        raise BuildableLandInputError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "request must be a BuildableLandRequest instance.",
        )
    if not isinstance(config, BuildableLandConfig):
        raise BuildableLandConfigurationError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "config must be a BuildableLandConfig instance.",
        )
    if not isinstance(include_details, bool):
        raise BuildableLandInputError(
            BuildableSpaceErrorCode.INVALID_REQUEST,
            "include_details must be a boolean.",
        )

    started_at = perf_counter()
    try:
        land = normalize_land_request(request.request, config)
        classifications = classify_edges(land)
        setbacks = resolve_setbacks(
            land,
            classifications,
            config.setback_profile,
        )
        setbacks_by_index = {item.edge_index: item for item in setbacks}
        tolerance = geometry_tolerance(land.boundary.points)
        clipped = land.boundary.points
        constraints: list[tuple[tuple[float, float], float]] = []
        for edge in land.edges:
            normal = unit_inward_normal(edge.segment)
            setback = setbacks_by_index[edge.source_edge_index].final_setback
            constant = dot(edge.segment.start, normal) + setback
            constraints.append((normal, constant))
            clipped = clip_half_plane(clipped, normal, constant, tolerance)
            if len(clipped) < 3:
                return _execution(
                    land,
                    None,
                    classifications,
                    include_details=include_details,
                    started_at=started_at,
                    status=BuildableLandStatus.NO_BUILDABLE_LAND,
                    outcome_message="The configured setbacks eliminate the buildable land.",
                )

        boundary = Polygon(clipped)
        area = polygon_area(boundary)
        if area <= tolerance or any(
            not math.isfinite(point.x) or not math.isfinite(point.y)
            for point in boundary.points
        ):
            return _execution(
                land,
                None,
                classifications,
                include_details=include_details,
                started_at=started_at,
                status=BuildableLandStatus.NO_BUILDABLE_LAND,
                outcome_message="The configured setbacks do not leave a positive buildable area.",
            )

        for point in boundary.points:
            if any(
                dot(point, normal) < constant - tolerance
                for normal, constant in constraints
            ):
                raise BuildableLandExecutionError(
                    BuildableSpaceErrorCode.BUILDABLE_LAND_CALCULATION_FAILED,
                    "The calculated buildable land violates a setback constraint.",
                )

        original_shape = ShapelyPolygon(
            [(point.x, point.y) for point in land.boundary.points]
        )
        buildable_shape = ShapelyPolygon(
            [(point.x, point.y) for point in boundary.points]
        )
        if (
            not buildable_shape.is_valid
            or not buildable_shape.equals(buildable_shape.convex_hull)
            or not original_shape.buffer(tolerance).covers(buildable_shape)
        ):
            raise BuildableLandExecutionError(
                BuildableSpaceErrorCode.BUILDABLE_LAND_CALCULATION_FAILED,
                "The calculated buildable land failed geometry validation.",
            )

        buildable_land = BuildableLand(
            boundary=boundary,
            area=area,
            edge_setbacks=setbacks,
        )
        return _execution(
            land,
            buildable_land,
            classifications,
            include_details=include_details,
            started_at=started_at,
        )
    except BuildableLandError:
        raise
    except (ArithmeticError, KeyError, StopIteration, ValueError) as exc:
        wrapped = BuildableLandExecutionError(
            BuildableSpaceErrorCode.BUILDABLE_LAND_CALCULATION_FAILED,
            "Buildable-land geometry calculation failed.",
        )
        raise wrapped from exc


__all__ = ["calculate_buildable_land"]
