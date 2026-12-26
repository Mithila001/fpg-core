"""Session-local natural ventilation analysis for V-01-A."""

from dataclasses import replace

from fpg_core.floor_plan_scoring import (
    NaturalVentilationEvaluation,
    NaturalVentilationScoringConfig,
    score_natural_ventilation_analysis,
)
from fpg_core.floor_plan_ventilation import (
    PhysicalMetricsConfig,
    PressureSolverConfig,
    VentilationConfig,
    analyze_prepared_airflow_network,
    prepare_airflow_network,
)
from fpg_core.geometry_analysis import WallAnalysisConfig

from experiments.p_series.p03a.export import export_stage

from .quantities import completed_floor_plan, completed_opening_stage


def _preparation_key(config: VentilationConfig) -> tuple:
    return (
        config.ceiling_height_m,
        config.standard_door_height_m,
        config.cased_opening_height_m,
        config.general_window_height_m,
        config.bathroom_window_height_m,
        config.open_garage_entrance_height_m,
        config.project_units_per_meter,
        config.max_straight_hallway_section_length_m,
    )


def evaluate_saved_plan(record, case, ventilation_config, scoring_config, cache):
    """Prepare, analyze and score a saved completed floor plan using Core APIs."""
    stage = completed_opening_stage(case)
    document = export_stage(record, case, stage)
    plan = completed_floor_plan(record, case)
    ventilation_config = replace(
        ventilation_config,
        project_units_per_meter=int(document["project_units_per_meter"]),
    )
    wall_config = WallAnalysisConfig(
        coordinate_scale=int(document["project_units_per_meter"])
    )
    identity = (record.get("run_id"), case.get("name"), id(case))
    if cache.get("identity") != identity:
        cache.clear()
        cache["identity"] = identity
    network = cache.get("network")
    preparation_key = (_preparation_key(ventilation_config), wall_config)
    if network is None or cache.get("preparation_key") != preparation_key:
        network = prepare_airflow_network(
            plan, ventilation_config, wall_config
        ).result
        cache["network"] = network
        cache["preparation_key"] = preparation_key
        cache.pop("analysis", None)
        cache.pop("evaluation", None)
    metrics_config = PhysicalMetricsConfig()
    if cache.get("physical_config") != (ventilation_config, metrics_config) or cache.get("analysis") is None:
        cache["analysis"] = analyze_prepared_airflow_network(
            network,
            ventilation_config,
            PressureSolverConfig(),
            metrics_config,
        ).result
        cache["physical_config"] = (ventilation_config, metrics_config)
        cache.pop("evaluation", None)
    if cache.get("scoring_config") != scoring_config or cache.get("evaluation") is None:
        cache["evaluation"] = score_natural_ventilation_analysis(
            cache["analysis"], scoring_config
        )
        cache["scoring_config"] = scoring_config
    cache["plan"] = plan
    cache["stage"] = stage
    return cache["evaluation"]


def room_name(plan, room_id):
    room = next((item for item in plan.rooms if item.id == room_id), None)
    return room.name if room is not None else str(room_id)


def saved_plan_available(case) -> bool:
    try:
        completed_opening_stage(case)
    except (AttributeError, TypeError, ValueError):
        return False
    return True


__all__ = [
    "NaturalVentilationEvaluation",
    "NaturalVentilationScoringConfig",
    "VentilationConfig",
    "evaluate_saved_plan",
    "room_name",
    "saved_plan_available",
]
