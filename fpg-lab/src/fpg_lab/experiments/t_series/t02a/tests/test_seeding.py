from copy import deepcopy
from random import Random
from types import SimpleNamespace as NS

import pytest

from fpg_lab.experiments.t_series.t02a import config
from fpg_lab.experiments.t_series.t02a.geometry import Encoding
from fpg_lab.experiments.t_series.t02a.seeding import initialize_seed


def make_encoding(*room_types):
    rooms = tuple(NS(id=f"{kind}_{i}", room_type=NS(value=kind),
                     size=NS(min_width=10, max_width=10, min_area=100,
                             max_area=100, width_axis=NS(value="any")))
                  for i, kind in enumerate(room_types))
    positions = tuple(range(0, 91, 10))
    prepared = NS(
        generation_spec=NS(rooms=rooms, floor=NS(width=90, length=90)),
        hallway_room_count_range=NS(minimum=0, maximum=room_types.count("hallway")),
        candidate_grid=NS(x_positions=positions, y_positions=positions),
    )
    return Encoding(prepared)


def settings(percent=100):
    return {"guided_percent": percent, "zone_count_per_axis": 3,
            "valid_zones": {"veranda": [[2, 1]], "kitchen": [[2, 3]]}}


def test_zero_percent_preserves_random_initializer_and_rng():
    encoding = make_encoding("veranda", "kitchen", "bedroom", "hallway")
    baseline, actual = Random(42), Random(42)
    for _ in range(20):
        genome, source = initialize_seed(encoding, actual, settings(0))
        assert source == "random"
        assert genome == encoding.initialize(baseline)
        assert actual.getstate() == baseline.getstate()


def test_guided_seed_respects_relative_front_back_preferences():
    encoding = make_encoding("veranda", "kitchen")
    for seed in range(30):
        genome, source = initialize_seed(encoding, Random(seed), settings())
        assert source == "guided_random"
        assert genome == initialize_seed(encoding, Random(seed), settings())[0]
        assert encoding.unpack(genome.vector()) == genome
        veranda, kitchen = encoding.decode(genome)
        assert veranda.back <= kitchen.y
        reversed_settings = settings()
        reversed_settings["valid_zones"]["veranda"] = [[2, 3]]
        reversed_settings["valid_zones"]["kitchen"] = [[2, 1]]
        reversed_genome, _ = initialize_seed(encoding, Random(seed), reversed_settings)
        veranda, kitchen = encoding.decode(reversed_genome)
        assert kitchen.back <= veranda.y


def test_mixed_seeds_and_optional_hallways_preserve_valid_genomes():
    encoding = make_encoding("veranda", "kitchen", "bedroom", "hallway")
    rng = Random(43)
    sources = set()
    hallway_counts = set()
    for _ in range(100):
        genome, source = initialize_seed(encoding, rng, settings(80))
        sources.add(source)
        hallway_counts.add(genome.hallway_count)
        assert encoding.unpack(genome.vector()) == genome
        rectangles = encoding.decode(genome)
        assert len(rectangles) == 3 + genome.hallway_count
        for i, a in enumerate(rectangles):
            for b in rectangles[i + 1:]:
                assert a.right <= b.x or b.right <= a.x or a.back <= b.y or b.back <= a.y
    assert sources == {"random", "guided_random"}
    assert hallway_counts == {0, 1}


def test_seeding_validation_and_independent_defaults(tmp_path, monkeypatch):
    original = settings(80)
    config.validate_seeding(original)
    for invalid in (
        {**original, "guided_percent": -1},
        {**original, "guided_percent": 101},
        {**original, "zone_count_per_axis": 0},
        {**original, "valid_zones": {"veranda": [[4, 1]]}},
        {**original, "valid_zones": {"veranda": [[2, 1], [2, 1]]}},
    ):
        with pytest.raises(ValueError):
            config.validate_seeding(invalid)
    config.validate_seeding({**original, "valid_zones": {"veranda": []}})
    import json
    defaults = tmp_path / "configuration.json"
    defaults.write_text(json.dumps({"seeding": original}), encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", defaults)
    old = {"zones": {"valid_zones": {"veranda": [[3, 3]]}}}
    before = deepcopy(old)
    normalized = config.with_seeding_defaults(old)
    assert normalized["seeding"] == original
    normalized["seeding"]["valid_zones"]["veranda"].clear()
    assert old == before
    assert config.with_seeding_defaults(old)["seeding"] == original
