"""Post-processing-owned geometry and room-specification safeguards."""
from __future__ import annotations

from ..domain import RoomRole, RoomType, RoomWidthAxis
from ..geometry_analysis import shared_boundary


def candidate_protection(
    floor_plan, context, before, after, changed_id, *, area_excess, width_excess,
    allow_corridor_expansion=False, old_contacts=None,
):
    """Preserve room size limits, existing geometry and wall contacts.

    No solver profile or solver constraint is consulted. The calling processor
    owns its expansion policy and validates boundary and overlap separately.
    """
    spec = context.specification
    if spec is None:
        return "missing room specification"
    rooms = [room for room in floor_plan.rooms if room.role is RoomRole.STANDARD]
    room = next((item for item in rooms if item.id == changed_id), None)
    matches = [item for item in spec.rooms if item.id == changed_id]
    if room is None or len(matches) != 1 or matches[0].room_type is not room.room_type:
        return "room specification cannot be resolved"
    size = matches[0].size
    shape = after[changed_id]
    tolerance = context.numeric.tolerance
    if not shape.buffer(tolerance).covers(before[changed_id]):
        return "room geometry removed"
    minx, miny, maxx, maxy = shape.bounds
    width, height = maxx - minx, maxy - miny
    measured_width = {
        RoomWidthAxis.X: width,
        RoomWidthAxis.Y: height,
        RoomWidthAxis.ANY: min(width, height),
    }.get(size.width_axis)
    if measured_width is None or min(width, height) + tolerance < size.min_width:
        return "room minimum width"
    corridor_repair = allow_corridor_expansion and room.room_type is RoomType.HALLWAY
    # A branched hallway's bounding box is not its corridor width.
    # Wall extension validates the actual corridor additions separately.
    if not corridor_repair and measured_width > size.max_width * (1 + width_excess) + tolerance:
        return "room maximum width"
    if shape.area + tolerance < size.min_area or (
        size.max_area > 0 and shape.area > size.max_area * (1 + area_excess) + tolerance
    ):
        return "room area limit"
    for other in rooms:
        if other.id == changed_id:
            continue
        # Only the before-state contacts are invariant within a repair round.
        # A joint trial must still measure contacts using both trial geometries.
        if old_contacts is None:
            old = shared_boundary(before[changed_id], before[other.id])
        else:
            key = (changed_id, other.id)
            if key not in old_contacts:
                old_contacts[key] = shared_boundary(before[changed_id], before[other.id])
            old = old_contacts[key]
        new = shared_boundary(shape, after[other.id])
        if old.difference(new).length > tolerance:
            return "shared-wall contact removed"
    return None
