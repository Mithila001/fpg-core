from __future__ import annotations

from ..config_decode import decode_dataclass
from ..generation_defaults import default_generation_document
from .config import (
    FloorPlanPostProcessingConfig,
    NumericPolicy,
    ProcessorUse,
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
from .validation import validate_config


# A named, reusable configuration preset. The "PROFILE" name is retained because
# profiles are useful presets; the request itself exposes this value as ``config``.
def decode_post_processing_profile(document) -> FloorPlanPostProcessingConfig:
    registry = create_default_registry()
    processors = []
    for use in document["processors"]:
        processor_id = use["processor_id"]
        settings = use["config"]
        if processor_id == "wall_extension":
            settings = {"rules": (), "exterior_steps": (), **settings}
        processors.append(
            ProcessorUse(
                processor_id,
                decode_dataclass(registry.resolve(processor_id).config_type, settings),
                required=use["required"],
                validate_after=use["validate_after"],
            )
        )
    config = FloorPlanPostProcessingConfig(
        name=document["name"],
        processors=tuple(processors),
        numeric=decode_dataclass(NumericPolicy, document["numeric"]),
        reject_existing_openings=document["reject_existing_openings"],
    )
    validate_config(config)
    return config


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


INITIAL_GENERATION_PROFILE = decode_post_processing_profile(
    default_generation_document()["post_processing"]
)
