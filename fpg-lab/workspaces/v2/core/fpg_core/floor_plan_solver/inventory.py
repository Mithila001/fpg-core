from dataclasses import replace

from ..domain import FloorPlan, FloorPlanGenerationSpec, RoomType
from .config import FloorPlanSolverConfig, HardConstraintUse
from .contracts import FloorPlanSolveRequest


def active_specification(spec: FloorPlanGenerationSpec, plan: FloorPlan) -> FloorPlanGenerationSpec:
    """Remove inactive hallway candidates and references, retaining all other room IDs."""
    active_ids = {str(room.id) for room in plan.rooms}
    rooms = tuple(room for room in spec.rooms
                  if room.room_type is not RoomType.HALLWAY or str(room.id) in active_ids)
    retained = {str(room.id) for room in rooms}
    relations = []
    for relation in spec.room_relations:
        if str(relation.source_room_id) not in retained:
            continue
        targets = tuple(target for target in relation.target_room_ids if str(target) in retained)
        if targets:
            relations.append(replace(relation, target_room_ids=targets))
    return replace(spec, rooms=rooms, room_relations=tuple(relations))

def prepare_refinement_request(
    spec: FloorPlanGenerationSpec,
    plan: FloorPlan,
    config: FloorPlanSolverConfig,
) -> FloorPlanSolveRequest:
    """Fix refinement to the solved inventory and seed it with the solved plan."""
    return FloorPlanSolveRequest(
        specification=active_specification(spec, plan),
        config=replace(config, hallway_count_range=None),
        existing_floor_plan=plan,
    )

def with_minimum_coverage(config: FloorPlanSolverConfig, ratio: float) -> FloorPlanSolverConfig:
    """Apply an effective floor coverage requirement to a solver profile."""
    if type(ratio) not in (int, float) or not 0 <= ratio <= 1:
        raise ValueError("Minimum coverage ratio must be between 0 and 1")
    return config.with_hard_constraints(HardConstraintUse("minimum_coverage", {"ratio": ratio}))
