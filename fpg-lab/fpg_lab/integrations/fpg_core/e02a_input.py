"""E02A's persistent library of immutable portable hint maps."""

from copy import deepcopy
from math import isfinite

from sqlalchemy import select

from fpg_lab.database.models.e02 import E02ASavedHintMap
from fpg_lab.integrations.fpg_core.hint_map import validate_export


def map_name(row):
    prefix = "Imported" if row.parent_id is None else "E02A-Variant"
    return f"{prefix}-{row.id:04d}"


def load_hint_maps(runtime) -> dict:
    with runtime.database.session_factory() as session:
        rows = session.scalars(select(E02ASavedHintMap).order_by(E02ASavedHintMap.id))
        return {map_name(row): row.document for row in rows}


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
    with runtime.database.session_factory() as session:
        row = E02ASavedHintMap(document=deepcopy(document))
        session.add(row)
        session.commit()
        return map_name(row)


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


def save_variant(runtime, parent_name: str, positions: dict) -> str:
    with runtime.database.session_factory() as session:
        try:
            parent_id = int(parent_name.rsplit("-", 1)[-1])
        except (AttributeError, ValueError):
            parent_id = None
        parent = session.get(E02ASavedHintMap, parent_id) if parent_id is not None else None
        if parent is None or map_name(parent) != parent_name:
            raise ValueError("The original hint map was not found")
        document = moved_document(parent.document, positions)
        document["e02a_variant"] = {"parent_map": parent_name}
        row = E02ASavedHintMap(parent_id=parent.id, document=document)
        session.add(row)
        session.commit()
        return map_name(row)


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
