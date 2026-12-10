"""M-A-1's JSON-backed library of portable hint maps."""

from copy import deepcopy
from math import isfinite

from fpg_lab.integrations.fpg_core.hint_map import validate_export


def load_hint_maps(runtime) -> dict:
    return runtime.store.maps()


def _add(state, document, parent=None):
    row_id = state["next_map_id"]
    state["next_map_id"] += 1
    prefix = "Imported" if parent is None else "M-A-1-Variant"
    name = f"{prefix}-{row_id:04d}"
    state["maps"][name] = deepcopy(document)
    return name


def validate_editor_document(document: dict):
    """Require real JSON numbers for the exact grid used by the canvas."""
    if not isinstance(document, dict):
        raise ValueError("Paste one complete portable hint map JSON object")
    spec = validate_export(document)
    candidate = document["candidate"]
    grid = candidate["grid"]
    values = (
        *grid["x_positions"],
        *grid["y_positions"],
        *(p[axis] for p in candidate["points"] for axis in ("x", "y")),
    )
    if any(type(value) not in (int, float) or not isfinite(value) for value in values):
        raise ValueError("Grid and point coordinates must be finite JSON numbers")
    return spec


def import_hint_map(runtime, document: dict) -> str:
    validate_editor_document(document)
    return runtime.store.edit_maps(lambda state: _add(state, document))


def moved_document(document: dict, positions: dict) -> dict:
    """Change only the coordinates, preserving the exact prepared specification."""
    validate_editor_document(document)
    result = deepcopy(document)
    points = result["candidate"]["points"]
    if not isinstance(positions, dict) or set(positions) != {p["room_id"] for p in points}:
        raise ValueError("Edited point identities must match the original map")
    changed = False
    for point in points:
        xy = positions[point["room_id"]]
        if not isinstance(xy, (tuple, list)) or len(xy) != 2 or any(
            type(v) not in (int, float) or not isfinite(v) for v in xy
        ):
            raise ValueError("Each hint must have two finite numeric coordinates")
        changed |= (point["x"], point["y"]) != tuple(xy)
        point["x"], point["y"] = xy
    if not changed:
        raise ValueError("Move at least one point before saving a variant")
    # Core enforces exact grid alignment, interior nodes, unique positions and IDs.
    validate_editor_document(result)
    return result


def _saved_map(state, name, expected_document=None):
    document = state["maps"].get(name)
    if document is None:
        raise ValueError("The saved hint map was not found; reload the page")
    if expected_document is not None and document != expected_document:
        raise ValueError("This hint map has changed; reload the page before editing")
    return document


def save_variant(runtime, parent_name: str, positions: dict, expected_document=None) -> str:
    def change(state):
        parent = _saved_map(state, parent_name, expected_document)
        document = moved_document(parent, positions)
        document["ma1_variant"] = {"parent_map": parent_name}
        return _add(state, document, parent_name)

    return runtime.store.edit_maps(change)


def update_hint_map(runtime, name: str, positions: dict, expected_document: dict) -> str:
    def change(state):
        document = _saved_map(state, name, expected_document)
        state["maps"][name] = moved_document(document, positions)
        return name

    return runtime.store.edit_maps(change)


def delete_hint_map(runtime, name: str, expected_document: dict) -> None:
    def change(state):
        _saved_map(state, name, expected_document)
        del state["maps"][name]

    runtime.store.edit_maps(change)


def select_hint_maps(maps: dict, name: str | None) -> dict:
    if name is None:
        if not maps:
            raise ValueError("No saved hint maps are available")
        selected = maps
    elif name in maps:
        selected = {name: maps[name]}
    else:
        raise ValueError(f"Hint map {name!r} was not found")
    for selected_name, document in selected.items():
        try:
            validate_editor_document(document)
        except Exception as exc:
            raise ValueError(f"Invalid hint map {selected_name!r}: {exc}") from exc
    return selected
