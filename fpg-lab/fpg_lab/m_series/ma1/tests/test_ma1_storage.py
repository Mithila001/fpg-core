import pytest

from fpg_lab.m_series.ma1 import hint_maps
from fpg_lab.m_series.ma1.runtime import Runtime
from fpg_lab.m_series.ma1.storage import Store


def test_local_profiles_and_setup_survive_reopen(tmp_path):
    store = Store(tmp_path)
    default = store.profile("research-default")
    store.save_profile("custom", default)
    store.set_setup("ma1_profile", "custom")
    reopened = Store(tmp_path)
    assert reopened.profile("custom") == default
    assert reopened.setup() == {"ma1_profile": "custom"}
    with pytest.raises(ValueError, match="already exists"):
        reopened.save_profile("custom", default)


def test_map_lifecycle_and_run_snapshot(tmp_path, monkeypatch):
    # The portable validator has its own shared tests; exercise local ownership.
    monkeypatch.setattr(hint_maps, "validate_editor_document", lambda value: None)
    with RuntimeContext(tmp_path) as runtime:
        document = {"candidate": {"points": [{"room_id": "r", "x": 1, "y": 2}]}}
        name = hint_maps.import_hint_map(runtime, document)
        run_id = runtime.store.create_run({"maps": hint_maps.load_hint_maps(runtime)})
        variant = hint_maps.save_variant(runtime, name, {"r": [2, 3]}, document)
        hint_maps.update_hint_map(runtime, name, {"r": [3, 4]}, document)
        with pytest.raises(ValueError, match="changed"):
            hint_maps.delete_hint_map(runtime, name, document)
        hint_maps.delete_hint_map(runtime, name, hint_maps.load_hint_maps(runtime)[name])
        assert hint_maps.load_hint_maps(runtime)[variant]["ma1_variant"]["parent_map"] == name
        assert runtime.store.read_run(run_id)["snapshot"]["maps"][name] == document
        assert hint_maps.import_hint_map(runtime, document) == "Imported-0003"


def test_cancel_and_recover(tmp_path):
    store = Store(tmp_path)
    run_id = store.create_run({"maps": {}})
    store.request_stop(run_id)
    with pytest.raises(InterruptedError):
        store.update_run(run_id, check_stop=True, status="running")
    store.recover()
    assert store.read_run(run_id)["status"] == "interrupted"
    assert store.create_run({"maps": {}}) > run_id


def test_local_default_profile_and_lock(tmp_path):
    with RuntimeContext(tmp_path) as runtime:
        validated = runtime.validate_profile(runtime.store.profile("research-default"))
        assert validated.config.floor_plan_solver is not None
        assert not hasattr(runtime, "database")
        with pytest.raises(RuntimeError, match="another process"):
            Runtime(tmp_path)
    with RuntimeContext(tmp_path) as runtime:
        assert runtime.store.profile("research-default")


class RuntimeContext:
    def __init__(self, root):
        self.runtime = Runtime(root)

    def __enter__(self):
        return self.runtime

    def __exit__(self, *_):
        self.runtime.close()
