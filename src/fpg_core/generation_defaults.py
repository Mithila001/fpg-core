"""Built-in configuration document for the V2 generation stages."""
from copy import deepcopy
from importlib.resources import files
from tomllib import load


def default_generation_document() -> dict:
    """Return a fresh, editable document in project units."""
    with files("fpg_core").joinpath("generation_defaults.toml").open("rb") as stream:
        return _decode_nulls(load(stream))


def _decode_nulls(value):
    if isinstance(value, dict):
        if value == {"__fpg_null__": True}:
            return None
        return {key: _decode_nulls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode_nulls(item) for item in value]
    return value


def compiled_generation_document(document: dict | None = None) -> dict:
    """Resolve room sizing and cross-stage dimensional and entrance requirements."""
    from .floor_plan_preprocessing.sizing import compile_generation_sizing

    document = default_generation_document() if document is None else deepcopy(document)
    policy = document["generation_policy"]
    compiled = compile_generation_sizing(document, policy)
    entrance = policy["opening_generation"]["main_entrance_policy"]
    overlap = max(14, entrance["minimum_shared_wall"],
                  entrance["door_width"] + 2 * entrance["minimum_clearance"])
    for stage in compiled["floor_plan_solver"].values():
        for use in stage["hard_constraints"]:
            if use["key"] == "circulation_relationships":
                use["settings"]["veranda_living_minimum_overlap"] = overlap
            elif use["key"] == "minimum_coverage":
                use["settings"]["ratio"] = policy["minimum_coverage_ratio"]
    return compiled
