from types import SimpleNamespace

from fpg_core.domain import (
    FloorPlan, FloorPlanGenerationSpec, FloorPlanRoom, FloorSpec, Point, Polygon,
    RoomId, RoomSizeSpec, RoomSpec, RoomType,
)
from fpg_core.floor_plan_post_processing.config import (
    NumericPolicy, VerandaExpansionConfig,
)
from fpg_core.floor_plan_post_processing.profiles import INITIAL_GENERATION_PROFILE
from fpg_core.floor_plan_post_processing.processors.veranda_expansion import (
    VerandaExpansionProcessor,
)


def rect(x0, y0, x1, y1):
    return Polygon((Point(x0, y0), Point(x1, y0), Point(x1, y1), Point(x0, y1)))


def expand_veranda(transverse_width, extension_distance):
    living = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living",
                           rect(0, 0, 20, 20 + extension_distance))
    veranda = FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda",
                            rect(20, 0, 20 + transverse_width, 20))
    plan = FloorPlan(rect(0, 0, 50, 50), [living, veranda])
    rooms = tuple(RoomSpec(room.id, room.room_type, room.name,
                           RoomSizeSpec(1, 100, 1, 10000)) for room in plan.rooms)
    specification = FloorPlanGenerationSpec(FloorSpec(50, 50), rooms, ())
    context = SimpleNamespace(numeric=NumericPolicy(1e-6, 1), specification=specification)
    outcome = VerandaExpansionProcessor().process(
        plan, context, VerandaExpansionConfig(min_expansion_width=10))
    return veranda, outcome


def test_veranda_expansion_requires_transverse_width_but_not_extension_distance():
    narrow, narrow_outcome = expand_veranda(5, 30)
    exact, exact_outcome = expand_veranda(10, 10)
    wide_short, wide_short_outcome = expand_veranda(15, 2)

    assert narrow_outcome.status.value == "no_change"
    assert max(point.y for point in narrow.boundary.points) == 20
    assert exact_outcome.status.value == "changed"
    assert max(point.y for point in exact.boundary.points) == 30
    assert wide_short_outcome.status.value == "changed"
    assert max(point.y for point in wide_short.boundary.points) == 22


def test_initial_generation_profile_uses_veranda_minimum_width_default():
    use = next(item for item in INITIAL_GENERATION_PROFILE.processors
               if item.processor_id == "veranda_expansion")
    assert use.config.min_expansion_width == 10


def test_corner_based_expansion_also_requires_minimum_section_width():
    living = FloorPlanRoom(RoomId("living"), RoomType.LIVING_ROOM, "Living",
                           rect(0, 0, 20, 20))
    veranda = FloorPlanRoom(RoomId("veranda"), RoomType.VERANDA, "Veranda",
                            rect(20, 20, 35, 25))
    plan = FloorPlan(rect(0, 0, 50, 50), [living, veranda])
    rooms = tuple(RoomSpec(room.id, room.room_type, room.name,
                           RoomSizeSpec(1, 100, 1, 10000)) for room in plan.rooms)
    context = SimpleNamespace(
        numeric=NumericPolicy(1e-6, 1),
        specification=FloorPlanGenerationSpec(FloorSpec(50, 50), rooms, ()),
    )

    outcome = VerandaExpansionProcessor().process(
        plan, context, VerandaExpansionConfig(min_expansion_width=10))

    assert outcome.status.value == "no_change"
