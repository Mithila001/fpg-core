import pytest
from pydantic import ValidationError

from fpg_lab.inputs import P02AInput
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec


def test_p02a_input_and_profile():
    request = {
        "floor_limits": {"max_width": 180, "max_length": 140},
        "aspect_ratio": "4:3",
        "rooms": [{"room_type": "bedroom", "id": "bedroom_1"}],
    }
    payload = {"floor_plan_request": request}
    settings = P02AInput.model_validate(payload)
    assert (settings.trial_count, settings.attempts_per_candidate, settings.time_limit_seconds) == (
        100,
        2,
        120,
    )
    for key, value in (
        ("trial_count", 1.5),
        ("attempts_per_candidate", 0),
        ("ideal_candidate_score", 101),
        ("time_limit_seconds", float("inf")),
    ):
        with pytest.raises(ValidationError):
            P02AInput.model_validate({**payload, key: value})

    codec = CoreConfigCodec()
    profile = dict(codec.default_configuration().payload)
    profile.pop("buildable_space")
    resolved = codec.decode_for_flow(profile, "p02a")
    assert resolved.buildable_space is None
    assert resolved.preprocessing is not None and resolved.openings is not None
