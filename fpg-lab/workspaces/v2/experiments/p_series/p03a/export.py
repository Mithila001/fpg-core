"""Export a portable floor plan from an P-03-A stage."""

from .openings import OPENING_STAGE


def export_stage(record, case, stage):
    plan = (stage["data"].get("result") or {}).get("floor_plan")
    if not plan:
        raise ValueError("The selected stage has no floor plan")
    snapshot = record["snapshot"]
    document_input = snapshot.get("input") or snapshot["maps"][case["name"]]
    specification = document_input["specification"]
    if case.get("active_specification"):
        if stage["name"] in ("Post-process", OPENING_STAGE):
            specification = case["active_specification"]
        else:
            # Export the selected stage's inventory, not unused initial candidates.
            actual = {str(room["id"]) for room in plan["rooms"]}
            rooms = [r for r in specification["rooms"] if r["room_type"] != "hallway" or str(r["id"]) in actual]
            retained = {str(r["id"]) for r in rooms}
            relations = []
            for relation in specification["room_relations"]:
                targets = [r for r in relation["target_room_ids"] if str(r) in retained]
                if str(relation["source_room_id"]) in retained and targets:
                    relations.append({**relation, "target_room_ids": targets})
            specification = {**specification, "rooms": rooms, "room_relations": relations}
    document = {
        "schema": "fpg-floor-plan",
        "version": 1,
        "floor_plan": (plan if stage["name"] == OPENING_STAGE
                       else {key: value for key, value in plan.items() if key != "openings"}),
        "specification": specification,
        "project_units_per_meter": document_input["project_units_per_meter"],
        "source": {
            "experiment": "p03a",
            "run_id": record["id"],
            "case": case["name"],
            "stage": stage["name"],
            "core_version": snapshot["core_version"],
        },
    }
    return document
