from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fpg_lab.foundation.configuration import read_config
from fpg_lab.foundation.settings import SOURCE_ROOT
from fpg_lab.workspace_manager.discovery import discover
from fpg_lab.workspace_manager.lifecycle import worker_command


def read_configuration_document(path: Path) -> tuple[dict[str, Any], str | None]:
    from infrastructure.core_integration.config_codec import CoreConfigurationError

    if not path.exists():
        raise CoreConfigurationError(f"Configuration file was not found: {path}")
    try:
        document = read_config(path)
    except (OSError, ValueError) as exc:
        raise CoreConfigurationError(
            f"Configuration file could not be read: {path}: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise CoreConfigurationError(f"{path} must contain a JSON object")

    payload = document.get("configuration_data", document)
    if not isinstance(payload, Mapping):
        raise CoreConfigurationError("configuration_data must be a JSON object")

    envelope_version = document.get("schema_version")
    return dict(payload), None if envelope_version is None else str(envelope_version)


def main() -> None:
    workspaces = {workspace.id: workspace for workspace in discover()}
    workspace_id = os.environ.get("FPG_LAB_WORKSPACE")
    if workspace_id is None:
        failures = []
        for workspace in workspaces.values():
            if not workspace.requires_core:
                command, *args = "verify", *sys.argv[1:]
            else:
                command, *args = workspace.core_check or "core-path", *(sys.argv[1:] if workspace.core_check else [])
            result = subprocess.run(
                worker_command(workspace, command, *args),
                cwd=SOURCE_ROOT,
            )
            if result.returncode:
                failures.append(f"{workspace.id} (code {result.returncode})")
        if failures:
            raise SystemExit("Workspace verification failed: " + ", ".join(failures))
        return

    workspace = workspaces.get(workspace_id)
    if workspace is None:
        raise SystemExit(f"Unknown workspace {workspace_id!r}")
    if not workspace.requires_core:
        result = subprocess.run(
            worker_command(workspace, "verify", *sys.argv[1:]),
            cwd=SOURCE_ROOT,
        )
        raise SystemExit(result.returncode)

    from infrastructure.core_integration.config_codec import (
        FLOW_REQUIRED_SECTIONS,
        CoreConfigCodec,
        CoreConfigurationError,
    )
    from infrastructure.settings import DEFAULTS

    parser = argparse.ArgumentParser(
        description=(
            "Verify the documented fpg-core public API and configuration mapping used by this Lab."
        )
    )
    parser.add_argument(
        "--system-config",
        type=Path,
        default=DEFAULTS / "system_configuration.default.toml",
    )
    args = parser.parse_args()

    try:
        payload, envelope_version = read_configuration_document(args.system_config)
        validated = CoreConfigCodec().validate_payload(payload)
        configuration_version = str(validated.payload["schema_version"])
        if envelope_version is not None and envelope_version != configuration_version:
            raise CoreConfigurationError(
                "The record schema_version must match "
                "configuration_data.schema_version: "
                f"{envelope_version!r} != {configuration_version!r}"
            )

        from fpg_core.candidate_circulation import (
            CandidateCirculationConfig,
            CandidateCirculationError,
            CandidateCirculationRequest,
            CirculationRouteRule,
            CirculationTrafficClass,
            DestinationSelection,
            RoutingCostProfile,
            refine_candidate_circulation,
        )
        from fpg_core.candidate_scoring import (
            CandidateScoringRequest,
            EvaluatorCategory,
            EvaluatorRule,
            create_default_config,
            create_default_registry,
            evaluate_candidate,
        )
        from fpg_core.candidate_search import (
            CandidateSearchConfig,
            CandidateSearchRequest,
            CandidateSearchSession,
            build_candidate_search_targets,
        )
        from fpg_core.domain import GridRoutingCostProfile, RoomType
        from fpg_core.floor_plan_openings import OpeningGenerationRequest, generate_openings
        from fpg_core.floor_plan_post_processing import (
            PostProcessingRequest,
            post_process_floor_plan,
        )
        from fpg_core.floor_plan_preprocessing import (
            FloorLimits,
            PreprocessingRequest,
            RequestedRoom,
            prepare_generation_input,
        )
        from fpg_core.floor_plan_scoring import FloorPlanScoringRequest, score_floor_plan
        from fpg_core.floor_plan_solver import (
            FloorPlanSolveRequest,
            RoomPlacementHint,
            generate_floor_plan,
        )

        for flow in FLOW_REQUIRED_SECTIONS:
            CoreConfigCodec().decode_for_flow(validated.payload, flow)
    except (CoreConfigurationError, ImportError) as exc:
        print(f"FPG Core verification failed:\n{exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    checked = (
        CandidateSearchRequest,
        CandidateSearchSession,
        CandidateSearchConfig,
        build_candidate_search_targets,
        CandidateCirculationConfig,
        CandidateCirculationError,
        CandidateCirculationRequest,
        CirculationRouteRule,
        CirculationTrafficClass,
        DestinationSelection,
        RoutingCostProfile,
        refine_candidate_circulation,
        CandidateScoringRequest,
        EvaluatorCategory,
        EvaluatorRule,
        create_default_config,
        create_default_registry,
        evaluate_candidate,
        GridRoutingCostProfile,
        RoomType,
        FloorLimits,
        PreprocessingRequest,
        RequestedRoom,
        prepare_generation_input,
        FloorPlanSolveRequest,
        RoomPlacementHint,
        generate_floor_plan,
        PostProcessingRequest,
        post_process_floor_plan,
        OpeningGenerationRequest,
        generate_openings,
        FloorPlanScoringRequest,
        score_floor_plan,
    )
    assert all(item is not None for item in checked)

    from fpg_core import __file__ as core_source

    print(f"Workspace: {workspace_id}\nCore source: {core_source}")
    print(f"FPG Core version: {validated.fpg_core_version}")
    print(f"Configuration schema: {configuration_version}")
    print(f"Configuration hash: {validated.config_hash}")
    print("Configuration mapping and validation: OK")
    print("Required public Core API imports and configuration mappings: OK")


if __name__ == "__main__":
    main()
