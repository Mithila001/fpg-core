"""Export a portable floor plan from an M-A-1 stage."""


def export_stage(record, case, stage):
    plan = (stage["data"].get("result") or {}).get("floor_plan")
    if not plan:
        raise ValueError("The selected stage has no floor plan")
    snapshot = record["snapshot"]
    document_input = snapshot.get("input") or snapshot["maps"][case["name"]]
    document = {
        "schema": "fpg-floor-plan",
        "version": 1,
        "floor_plan": {key: value for key, value in plan.items() if key != "openings"},
        "specification": document_input["specification"],
        "project_units_per_meter": document_input["project_units_per_meter"],
        "source": {
            "experiment": "ma1",
            "run_id": record["id"],
            "case": case["name"],
            "stage": stage["name"],
            "core_version": snapshot["core_version"],
        },
    }
    return document
