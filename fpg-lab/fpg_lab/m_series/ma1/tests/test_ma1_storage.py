import pytest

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


def test_run_snapshot_is_independent(tmp_path):
    store = Store(tmp_path)
    document = {"request": {"rooms": []}, "selected_hallway_count": 2}
    run_id = store.create_run(document)
    document["selected_hallway_count"] = 3
    assert store.read_run(run_id)["snapshot"]["selected_hallway_count"] == 2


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
