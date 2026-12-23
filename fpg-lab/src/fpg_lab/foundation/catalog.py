"""Shared floor-plan templates and comparison profiles for the T trials."""

import json

from .settings import DEFAULTS, LOCAL_CONFIG


def trial_catalog():
    path = LOCAL_CONFIG / "trial-catalog.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    templates = [
        {"id": index, **json.loads(path.read_text(encoding="utf-8"))}
        for index, path in enumerate(sorted(DEFAULTS.glob("floor_plan_template.*.json")), 1)
    ]
    return {"templates": templates, "profiles": []}
