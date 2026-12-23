"""The selected hallway IDs, not the candidate inventory, reach fixed refinement."""
from types import SimpleNamespace

from fpg_core.domain import RoomType
from fpg_lab.foundation.configuration import read_config
from fpg_lab.experiments.m_series.ma1 import flow
from fpg_lab.experiments.m_series.ma1.runtime import Runtime
from fpg_lab.experiments.m_series.ma1.storage import ROOT, read_json


def test_active_specification_filters_only_unselected_hallways(tmp_path):
    runtime = Runtime(tmp_path)
    try:
        snapshot = flow.prepare(runtime, read_config(ROOT / "requirements.average.toml"),
                                hallway_mode="solver", hallway_min=1, hallway_max=3, random_seed=7)
        spec = flow.SPEC.validate_python(snapshot["input"]["specification"])
        halls = [r for r in spec.rooms if r.room_type is RoomType.HALLWAY]
        required = [r for r in spec.rooms if r.room_type is not RoomType.HALLWAY]
        plan = SimpleNamespace(rooms=[*required, halls[1]])
        active = flow.active_specification(spec, plan)
        ids = {str(r.id) for r in active.rooms}
        assert ids == {str(r.id) for r in plan.rooms}
        assert len([r for r in active.rooms if r.room_type is RoomType.HALLWAY]) == 1
        assert all(str(rel.source_room_id) in ids
                   and all(str(target) in ids for target in rel.target_room_ids)
                   for rel in active.room_relations)
    finally:
        runtime.close()
