"""Mandatory inventory evaluation."""

from ..domain import Candidate, Requirements, RoomType
from .common import _finding, _rr


def _evaluate_inventory(candidate: Candidate, req: Requirements):
    results = []
    expected = {item.id: item for item in req.rooms}
    actual = {room.id: room for room in candidate.rooms}
    missing = sorted(set(expected) - set(actual))
    extra = sorted(room_id for room_id in set(actual) - set(expected) if actual[room_id].type != RoomType.HALLWAY)
    wrong = sorted(key for key in set(expected) & set(actual) if expected[key].type != actual[key].type)
    failures = []
    if missing or extra or wrong:
        failures.append(_finding("IN-01", "ROOM_INVENTORY_MISMATCH", "Candidate rooms do not match trusted requested identities and types.", tuple(missing + extra + wrong), {"missing": missing, "extra": extra, "wrong_type": wrong}, "exact requested inventory"))
    results.append(_rr("IN-01", failures))
    failures = []
    known = set(actual)
    for room in candidate.rooms:
        if room.attached_to is not None and (room.attached_to not in known or room.attached_to == room.id):
            failures.append(_finding("IN-02", "INVALID_ROOM_REFERENCE", "Room association is unresolved or self-referential.", (room.id, room.attached_to)))
    for opening in candidate.openings:
        if len(set(opening.rooms)) != len(opening.rooms) or any(owner not in known for owner in opening.rooms):
            failures.append(_finding("IN-02", "INVALID_OPENING_REFERENCE", "Opening owners must be distinct existing rooms.", (opening.id, *opening.rooms)))
    results.append(_rr("IN-02", failures))
    failures = []
    by_room = {room.id: room for room in candidate.rooms}
    ensuites = [room for room in candidate.rooms if room.type == RoomType.ATTACHED_BATHROOM]
    counts = {}
    for bathroom in ensuites:
        owner = bathroom.attached_to
        if owner is None or owner not in by_room or by_room[owner].type != RoomType.BEDROOM:
            failures.append(_finding("IN-03", "ENSUITE_OWNER_INVALID", "Attached bathroom must name one existing bedroom owner.", (bathroom.id, owner) if owner else (bathroom.id,)))
        else:
            counts[owner] = counts.get(owner, 0) + 1
    for owner, count in counts.items():
        if count > 1:
            failures.append(_finding("IN-03", "TOO_MANY_ENSUITES", "A bedroom has more than one attached bathroom.", (owner,), count, 1, "rooms"))
    for requested in req.rooms:
        room = by_room.get(requested.id)
        if room and requested.attached_to is not None and room.attached_to != requested.attached_to:
            failures.append(_finding("IN-03", "ENSUITE_ASSOCIATION_MISMATCH", "Candidate does not preserve trusted bathroom ownership.", (room.id, requested.attached_to, room.attached_to)))
    results.append(_rr("IN-03", failures))
    return results
