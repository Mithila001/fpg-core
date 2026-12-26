"""Generate the configuration constructor field catalog from Core dataclasses."""

from __future__ import annotations

import argparse
import importlib
import sys
from dataclasses import MISSING, fields, is_dataclass
from enum import Enum
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "reference" / "configuration.md"
sys.path.insert(0, str(ROOT / "src"))

MODULES = (
    ("fpg_core.config", "Package aggregate", "shared_contracts.md#package-wide-aggregate-configuration"),
    ("fpg_core.buildable_land.config", "Buildable Land", "buildable_land.md#configuration"),
    ("fpg_core.usable_land.config", "Usable Land", "usable_land.md#configuration"),
    ("fpg_core.floor_plan_preprocessing.config", "Floor Plan Preprocessing", "floor_plan_preprocessing.md#configuration"),
    ("fpg_core.candidate_search.config", "Candidate Search", "candidate_search.md#configuration"),
    ("fpg_core.candidate_circulation.config", "Candidate Circulation", "candidate_circulation.md#configuration"),
    ("fpg_core.candidate_scoring.config", "Candidate Scoring", "candidate_scoring.md#configuration"),
    ("fpg_core.floor_plan_solver.config", "Floor Plan Solver", "floor_plan_solver.md#configuration"),
    ("fpg_core.floor_plan_solver.profiles", "Floor Plan Solver", "floor_plan_solver.md#built-in-profile-construction"),
    ("fpg_core.floor_plan_post_processing.config", "Floor Plan Post-Processing", "floor_plan_post_processing.md#configuration"),
    ("fpg_core.floor_plan_openings.config", "Floor Plan Openings", "floor_plan_openings.md#configuration"),
    ("fpg_core.floor_plan_scoring.config", "Floor Plan Scoring", "floor_plan_scoring.md#configuration"),
    ("fpg_core.floor_plan_scoring", "Floor Plan Scoring Evaluators", "floor_plan_scoring.md#architectural-and-functional-quality"),
    ("fpg_core.floor_plan_quantities.config", "Floor Plan Quantities", "floor_plan_quantities.md#configuration"),
    ("fpg_core.floor_plan_ventilation.config", "Floor Plan Ventilation", "floor_plan_ventilation.md#defaults-and-units"),
    ("fpg_core.geometry_analysis.wall_config", "Geometry Analysis", "geometry_analysis.md#wall-analysis-configuration"),
)
NAME_PARTS = ("Config", "Policy", "Profile", "Rule", "Settings", "Catalog")
NESTED_MODELS = {
    "HardConstraintUse", "ProcessorUse", "RoomRelationReference",
    "RoomSizeReference", "SoftConstraintUse", "TileDimensions",
}


def _type_name(annotation: object) -> str:
    return (str(annotation).replace("typing.", "")
            .replace("<class '", "").replace("'>", "")
            .replace(" | ", " \\| "))


def _value(value: object) -> str:
    if isinstance(value, Enum):
        return repr(value.value)
    if isinstance(value, (str, int, float, bool, type(None))):
        return repr(value)
    if is_dataclass(value) and not isinstance(value, type):
        return f"{type(value).__name__}(...)"
    if isinstance(value, (tuple, list, dict)):
        rendered = repr(value)
        return rendered if len(rendered) <= 100 else "nested value; see feature reference"
    return type(value).__name__


def render() -> str:
    lines = [
        "# Configuration reference",
        "",
        "This catalog is generated from the current public Core configuration dataclasses. It records constructor field types and constructor defaults; it does not replace the linked feature contract, which documents field purpose, units, enforced ranges, enum choices, cross-field rules, and effective profile defaults.",
        "",
        "A field marked **Required** has no dataclass constructor default. A field marked **Factory** is created per instance. Feature-level built-in profiles may override constructor defaults and are linked below. Values and constraints not enforced by Core are not presented as guarantees.",
        "",
        "See [configuration ownership and effective defaults](shared_contracts.md#package-wide-aggregate-configuration) for each aggregate section, project scales, and the authored generation policy. The [consumer workflow](../API_GUIDE.md#generation-defaults) shows how to edit a complete snapshot and pass the reconstructed settings to a Core operation. Full and Average room requirements are documented in [requirement presets](requirements.md).",
        "",
    ]
    seen_models: set[type] = set()
    for module_name, feature, doc in MODULES:
        module = importlib.import_module(module_name)
        models = sorted(
            {value for value in vars(module).values()
             if isinstance(value, type)
             and (value.__module__ == module_name
                  or (module_name == "fpg_core.floor_plan_scoring"
                      and value.__module__.startswith(f"{module_name}.evaluators.")))
             and is_dataclass(value)
             and (value.__name__ in NESTED_MODELS
                  or any(part in value.__name__ for part in NAME_PARTS))
             and value not in seen_models},
            key=lambda item: item.__name__,
        )
        if not models:
            continue
        seen_models.update(models)
        lines.extend([f"## {feature}", "", f"[Field behavior, units, and validation]({doc})", ""])
        for model in models:
            lines.extend([f"### `{model.__name__}`", "",
                          "| Field | Type | Constructor default |",
                          "|---|---|---|"])
            for item in fields(model):
                if not item.init:
                    continue
                if item.default is not MISSING:
                    default = _value(item.default)
                elif item.default_factory is not MISSING:
                    default = "Factory"
                else:
                    default = "**Required**"
                lines.append(f"| `{item.name}` | `{_type_name(item.type)}` | {default} |")
            lines.append("")
    lines.extend([
        "## Usage example",
        "",
        "```python",
        "from fpg_core import configuration_to_document, decode_configuration_document",
        "from fpg_core.candidate_search import CandidateSearchConfig",
        "",
        "document = configuration_to_document(CandidateSearchConfig(trial_count=80))",
        "document[\"random_seed\"] = 42",
        "config = decode_configuration_document(CandidateSearchConfig, document)",
        "```",
        "",
    ])
    lines.extend([
        "## Effective default entry points",
        "",
        "| Scope | Entry point | Consumer-owned inputs |",
        "|---|---|---|",
        "| Generation document | `default_generation_document()` | none; returns a fresh editable document |",
        "| Compiled generation document | `compiled_generation_document(document=None)` | optional authored document; returns compiled derived values |",
        "| Aggregate | `create_default_fpg_core_config(buildable_space, ...)` | required `BuildableSpaceConfig`; optional candidate circulation |",
        "| Complete aggregate snapshot | `default_fpg_core_config_document(buildable_space, ...)` | fresh JSON-compatible effective settings, including consumer buildable-space policy |",
        "| Snapshot reconstruction | `decode_fpg_core_config_snapshot(document)` | complete serialized aggregate snapshot; unknown or missing fields are rejected |",
        "| Full / Average requirements | `requirement_document(name)` / `requirement_preset(name)` | preset name; document result is fresh and editable |",
        "| Custom requirement | `decode_requirement_document(document, config=None)` | requirement document; optional preprocessing policy |",
        "",
        "Feature roots expose individual default and profile constructors where available. See the linked feature contract for their effective values and validation rules.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            print(f"configuration reference is stale: {OUTPUT.relative_to(ROOT)}")
            return 1
        print("configuration reference is current")
        return 0
    OUTPUT.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
