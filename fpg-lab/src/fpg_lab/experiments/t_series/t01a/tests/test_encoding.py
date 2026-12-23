from types import SimpleNamespace

import numpy as np
import pytest
from fpg_core.domain import (
    FloorPlanGenerationSpec,
    FloorSpec,
    HallwayRoomCountRange,
    ResolvedCandidateGrid,
    RoomId,
    RoomSizeSpec,
    RoomSpec,
    RoomType,
)

from fpg_lab.experiments.t_series.t01a.diversity import measure
from fpg_lab.experiments.t_series.t01a.encoding import Encoding


def prepared():
    size = RoomSizeSpec(1, 4, 1, 16)
    rooms = tuple(
        RoomSpec(RoomId(name), kind, name, size)
        for name, kind in (
            ("living", RoomType.LIVING_ROOM),
            ("bed", RoomType.BEDROOM),
            ("h1", RoomType.HALLWAY),
            ("h2", RoomType.HALLWAY),
        )
    )
    return SimpleNamespace(
        generation_spec=FloorPlanGenerationSpec(FloorSpec(8, 8), rooms, ()),
        candidate_grid=ResolvedCandidateGrid(tuple(range(0, 10, 2)), tuple(range(0, 10, 2))),
        hallway_room_count_range=HallwayRoomCountRange(maximum=2),
        generation_spec_for_candidate=lambda candidate: candidate,
    )


def test_encoding_and_descriptors():
    source = prepared()
    encoding = Encoding(source)
    vectors = encoding.initialize(np.random.default_rng(42), 2)
    assert np.array_equal(vectors, encoding.initialize(np.random.default_rng(42), 2))
    vector = np.array([1, 1, 3, 3, 1, 1, 1, 1, 1], dtype=float)
    original = vector.copy()
    candidate, repairs = encoding.decode(vector)
    assert np.array_equal(vector, original)
    assert [p.room_id for p in candidate.points] == ["living", "bed", "h1"]
    assert repairs == 1
    assert (candidate.points[-1].x, candidate.points[-1].y) == (2, 4)
    result = measure(source, candidate)
    assert (result.horizontal, result.vertical, result.hallway_count) == (0.5, 0.5, 1)
    assert result.room_spread == pytest.approx(0.5)
    assert result.garage_x is None and result.veranda_x is None
    assert result.hallway_spread is None
    assert result.archive_values() == pytest.approx([0.5, 0.5, 1, 0, 0, 0.5, 0])
    with pytest.raises(ValueError):
        encoding.decode([float("nan")] * len(vector))


def test_mirrored_and_missing_groups():
    from dataclasses import replace

    from fpg_core.domain import CandidateMap

    source = prepared()
    encoding = Encoding(source)
    forward, _ = encoding.decode([1, 1, 3, 3, 2, 2, 1, 2, 1])
    reverse, _ = encoding.decode([3, 3, 1, 1, 2, 2, 1, 2, 1])
    a, b = measure(source, forward), measure(source, reverse)
    assert (a.horizontal, a.vertical) == (-b.horizontal, -b.vertical)
    source.generation_spec = replace(
        source.generation_spec,
        rooms=tuple(
            room for room in source.generation_spec.rooms if room.room_type is not RoomType.BEDROOM
        ),
    )
    points = tuple(p for p in forward.points if p.room_type is not RoomType.BEDROOM)
    missing = measure(source, CandidateMap(source.candidate_grid, points))
    assert not missing.relative_applicable
    assert (missing.horizontal, missing.vertical) == (0, 0)
    # A prepared group that vanishes in refinement is a contract error.
    source = prepared()
    with pytest.raises(ValueError, match="disappeared"):
        measure(source, CandidateMap(source.candidate_grid, points))


def test_expanded_axes_and_mirrored_positions():
    from dataclasses import replace
    from math import hypot

    from fpg_core.domain import CandidateMap, CandidatePoint
    from fpg_lab.experiments.t_series.t01a.config import Settings

    source = prepared()
    size = source.generation_spec.rooms[0].size
    source.generation_spec = replace(
        source.generation_spec,
        rooms=source.generation_spec.rooms + (
            RoomSpec(RoomId("garage"), RoomType.GARAGE, "Garage", size),
            RoomSpec(RoomId("veranda"), RoomType.VERANDA, "Veranda", size),
        ),
    )
    coords = ((2, 2), (6, 6), (2, 4), (6, 4), (2, 6), (6, 2))

    def candidate(mirror=False):
        return CandidateMap(source.candidate_grid, tuple(
            CandidatePoint(room_id=room.id, room_type=room.room_type,
                           x=8-x if mirror else x, y=y)
            for room, (x, y) in zip(source.generation_spec.rooms, coords, strict=True)
        ))

    a, b = measure(source, candidate()), measure(source, candidate(True))
    assert (a.garage_x, a.veranda_x) == (0.25, 0.75)
    assert (b.garage_x, b.veranda_x) == (0.75, 0.25)
    assert a.hallway_count == 2
    assert a.hallway_spread == pytest.approx(4 / hypot(8, 8))
    assert a.room_spread == pytest.approx(b.room_spread)
    assert a.hallway_spread == pytest.approx(b.hallway_spread)
    settings = Settings()
    axes = settings.axes(source)
    assert settings.dimensions(source) == (3, 3, 3, 3, 3, 3, 3)
    assert axes[0]["range"] == (-0.5, 0.5)
    assert axes[0]["min"] == -1
    assert Settings().dimensions(prepared()) == (3, 3, 3, 1, 1, 3, 3)
    with pytest.raises(ValueError, match="10,000"):
        Settings(room_spread_bins=100).axes(source)
