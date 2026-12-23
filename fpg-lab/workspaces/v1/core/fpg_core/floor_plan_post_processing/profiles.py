from __future__ import annotations

from .config import (
    FloorPlanPostProcessingConfig,
    GridSnapConfig,
    HallwayMergeConfig,
    PlaceholderRemovalConfig,
    ProcessorUse,
    RectilinearSimplificationConfig,
    WallExtensionConfig,
    VerandaExpansionConfig,
)
from .processors import (
    GridSnapProcessor,
    HallwayMergeProcessor,
    RectilinearSimplificationProcessor,
    RemovePlaceholderRoomsProcessor,
    WallExtensionProcessor,
)
from .processors.veranda_expansion import VerandaExpansionProcessor
from .registry import ProcessorRegistry

# A named, reusable configuration preset. The "PROFILE" name is retained because
# profiles are useful presets; the request itself exposes this value as ``config``.
INITIAL_GENERATION_PROFILE = FloorPlanPostProcessingConfig(
    name="initial_generation",
    processors=(
        ProcessorUse(
            "remove_placeholder_rooms",
            PlaceholderRemovalConfig(),
            required=True,
            validate_after=True,
        ),
        ProcessorUse("grid_snap", GridSnapConfig(), required=True, validate_after=True),
        ProcessorUse("veranda_expansion", VerandaExpansionConfig()),
        ProcessorUse("wall_extension", WallExtensionConfig()),
        ProcessorUse("hallway_merge", HallwayMergeConfig()),
        ProcessorUse("rectilinear_simplification", RectilinearSimplificationConfig()),
    ),
)


def create_default_registry() -> ProcessorRegistry:
    return ProcessorRegistry(
        (
            VerandaExpansionProcessor(),
            WallExtensionProcessor(),
            RemovePlaceholderRoomsProcessor(),
            HallwayMergeProcessor(),
            GridSnapProcessor(),
            RectilinearSimplificationProcessor(),
        )
    )
