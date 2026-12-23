"""Shared floor-plan templates and comparison profiles for the T trials."""

import json

from .configuration import local_document
from .settings import DEFAULTS, LOCAL_CONFIG


def trial_catalog():
    catalog = local_document(LOCAL_CONFIG / "trial-catalog.toml")
    if catalog is not None:
        return catalog
    templates = [
        {"id": index, **json.loads(path.read_text(encoding="utf-8"))}
        for index, path in enumerate(sorted(DEFAULTS.glob("floor_plan_template.*.json")), 1)
    ]
    return {"templates": templates, "profiles": []}
