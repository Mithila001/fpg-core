from __future__ import annotations

from ..domain import RoomType
from ..generation_defaults import default_generation_document
from .config import (
    ExteriorBoundaryRegularizationConfig,
    ExteriorStepPolicy,
    FloorPlanPostProcessingConfig,
    GridSnapConfig,
    HallwayMergeConfig,
    NumericPolicy,
    PlaceholderRemovalConfig,
    ProcessorUse,
    RectilinearSimplificationConfig,
    VerandaExpansionConfig,
    WallExtensionConfig,
    WallExtensionRule,
)
from .processors import (
    ExteriorBoundaryRegularizationProcessor,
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
def decode_post_processing_profile(document) -> FloorPlanPostProcessingConfig:
    def wall_extension(config):
        options = dict(config)
        options["rules"] = tuple(
            WallExtensionRule(**{**rule, "room_type": RoomType(rule["room_type"])})
            for rule in options.get("rules", ())
        )
        options["exterior_steps"] = tuple(
            ExteriorStepPolicy(**step) for step in options.get("exterior_steps", ())
        )
        return WallExtensionConfig(**options)

    constructors = {
        "remove_placeholder_rooms": lambda config: PlaceholderRemovalConfig(),
        "grid_snap": lambda config: GridSnapConfig(**config),
        "veranda_expansion": lambda config: VerandaExpansionConfig(**config),
        "wall_extension": wall_extension,
        "exterior_boundary_regularization": lambda config: ExteriorBoundaryRegularizationConfig(**config),
        "hallway_merge": lambda config: HallwayMergeConfig(**config),
        "rectilinear_simplification": lambda config: RectilinearSimplificationConfig(),
    }
    return FloorPlanPostProcessingConfig(
        name=document["name"],
        processors=tuple(
            ProcessorUse(
                use["processor_id"], constructors[use["processor_id"]](use["config"]),
                required=use["required"], validate_after=use["validate_after"],
            )
            for use in document["processors"]
        ),
        numeric=NumericPolicy(**document["numeric"]),
        reject_existing_openings=document["reject_existing_openings"],
    )


INITIAL_GENERATION_PROFILE = decode_post_processing_profile(
    default_generation_document()["post_processing"]
)


def create_default_registry() -> ProcessorRegistry:
    return ProcessorRegistry(
        (
            VerandaExpansionProcessor(),
            WallExtensionProcessor(),
            ExteriorBoundaryRegularizationProcessor(),
            RemovePlaceholderRoomsProcessor(),
            HallwayMergeProcessor(),
            GridSnapProcessor(),
            RectilinearSimplificationProcessor(),
        )
    )
