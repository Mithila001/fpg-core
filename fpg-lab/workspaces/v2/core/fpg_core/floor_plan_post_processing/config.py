from __future__ import annotations

from dataclasses import dataclass, field

from ..domain import RoomType


@dataclass(frozen=True)
class NumericPolicy:
    """Numerical tolerances and grid settings used by the pipeline."""

    tolerance: float = 1e-6
    grid_size: float = 1.0


@dataclass(frozen=True)
class WallExtensionRule:
    room_type: RoomType
    max_distance: float
    flexibility: float = 0.5


@dataclass(frozen=True)
class ExteriorStepPolicy:
    direction: str
    minimum_depth: float
    minimum_segment_length: float
    preferred_max_steps: int


@dataclass(frozen=True)
class WallExtensionConfig:
    rules: tuple[WallExtensionRule, ...] = (
        WallExtensionRule(RoomType.VERANDA, 40, 0.9),
        WallExtensionRule(RoomType.LIVING_ROOM, 20, 0.95),
        WallExtensionRule(RoomType.KITCHEN, 10, 0.65),
        WallExtensionRule(RoomType.HALLWAY, 50, 0.85),
        WallExtensionRule(RoomType.BEDROOM, 10, 0.45),
    )
    exterior_steps: tuple[ExteriorStepPolicy, ...] = (
        ExteriorStepPolicy("left", 10, 10, 2),
        ExteriorStepPolicy("right", 10, 10, 2),
        ExteriorStepPolicy("back", 8, 8, 3),
        ExteriorStepPolicy("front", 5, 5, 4),
    )
    # Discovery threshold for optional recess improvements; required defects
    # have their own independent classification threshold.
    max_recess_ratio: float = 0.0
    max_recess_levels: int = 1
    min_pocket_area: float = 1.0
    min_contact_length: float = 3.0
    min_residual_edge: float = 1.0
    min_extension_width: float = 3.0
    min_extension_depth: float = 1.0
    hallway_min_extension_width: float = 2.0
    hallway_min_extension_depth: float = 1.0
    max_area_excess: float = 0.05
    max_width_excess: float = 0.05
    max_iterations: int = 20
    max_candidate_evaluations: int = 4000
    transformation_version: str = "wall_extension:v8"
    max_extensions_per_room: int = 2
    max_relative_area_growth: float = 0.35
    max_partial_depth_to_width: float = 0.75
    min_partial_wall_coverage: float = 0.20
    max_central_depth_fraction: float = 0.15
    hallway_max_widening_width: float = 40.0
    hallway_max_widening_depth: float = 10.0
    max_round_candidate_evaluations: int = 1000
    micro_repair_max_depth: float = 2.0
    micro_repair_max_relative_area: float = 0.10
    required_recess_ratio: float = 1.0
    repair_optional_recesses: bool = False


@dataclass(frozen=True)
class ExteriorBoundaryRegularizationConfig:
    maximum_front_offset: float = 8.0
    maximum_other_offset: float = 5.0
    general_max_shrinkage: float = 3.0
    general_max_expansion: float = 5.0
    hallway_max_shrinkage: float = 0.0
    hallway_max_expansion: float = 3.0
    veranda_max_shrinkage: float = 5.0
    veranda_max_expansion: float = 15.0


@dataclass(frozen=True)
class VerandaExpansionConfig:
    enabled: bool = True
    max_area_excess: float = 0.05
    max_width_excess: float = 0.05
    min_expansion_width: float = 10.0


@dataclass(frozen=True)
class PlaceholderRemovalConfig:
    pass


@dataclass(frozen=True)
class HallwayMergeConfig:
    minimum_shared_wall: float = 10.0


@dataclass(frozen=True)
class GridSnapConfig:
    grid_size: float | None = None


@dataclass(frozen=True)
class RectilinearSimplificationConfig:
    pass


@dataclass(frozen=True)
class ProcessorUse:
    """Configuration for one processor in the ordered pipeline."""

    processor_id: str
    config: object
    required: bool = False
    validate_after: bool = False


@dataclass(frozen=True)
class FloorPlanPostProcessingConfig:
    """Complete reusable configuration for floor-plan post-processing."""

    name: str
    processors: tuple[ProcessorUse, ...]
    numeric: NumericPolicy = field(default_factory=NumericPolicy)
    reject_existing_openings: bool = True
