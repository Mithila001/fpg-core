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

from fpg_lab.t_series.t01a.diversity import measure
from fpg_lab.t_series.t01a.encoding import Encoding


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
