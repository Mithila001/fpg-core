"""Portable hint-map export for selected elites."""

from fpg_lab.foundation.core_integration.hint_map import validate_export


def export(manifest, elite):
    record = elite["record"]
    result = {
        "version": 1,
        "request": manifest["request"],
        "candidate": record["refined"],
        "specification": record["specification"],
        "project_units_per_meter": manifest["profile"]["project_units_per_meter"],
        "source": {"run_id": manifest["run_id"], "evaluation_id": elite["evaluation_id"]},
    }
    validate_export(result)
    return result
