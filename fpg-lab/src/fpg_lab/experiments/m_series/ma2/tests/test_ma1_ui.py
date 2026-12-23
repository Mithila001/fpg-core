from fpg_lab.experiments.m_series.ma2.ui import _completion_sound


def test_completion_sounds_only_follow_active_runs():
    assert _completion_sound("running", "completed") == "success"
    assert _completion_sound("queued", "failed") == "failure"
    assert _completion_sound(None, "completed") is None
    assert _completion_sound("running", "terminated") is None
