from __future__ import annotations
from dataclasses import replace
from typing import Any
from .config_codec import ResolvedSystemConfiguration


class FpgCoreAdapterError(RuntimeError):
    pass


class FpgCoreAdapter:
    def __init__(self, configuration: ResolvedSystemConfiguration) -> None:
        self.configuration = configuration
        self.core_config = configuration
        self.config_document = configuration.document

    def _required(self, section: str) -> Any:
        value = getattr(self.core_config, section)
        if value is None:
            raise FpgCoreAdapterError(f"Required configuration section {section!r} is missing")
        return value

    @staticmethod
    def execution_mode(*, debug: bool) -> Any:
        from fpg_core.domain import ExecutionMode

        return ExecutionMode.DEBUG if debug else ExecutionMode.PRODUCTION

    def preprocess(
        self,
        floor_plan_request: dict[str, Any],
        *,
        debug: bool,
    ) -> Any:
        from fpg_core.domain import RoomType
        from fpg_core.floor_plan_preprocessing import (
            FloorLimits,
            PreprocessingInput,
            PreprocessingRequest,
            RequestedRoom,
            prepare_generation_input,
        )

        try:
            limits_payload = floor_plan_request["floor_limits"]
            rooms_payload = floor_plan_request["rooms"]
            aspect_ratio = floor_plan_request["aspect_ratio"]
        except KeyError as exc:
            raise FpgCoreAdapterError(
                f"floor_plan_request is missing required field {exc.args[0]!r}"
            ) from exc
        if not isinstance(limits_payload, dict):
            raise FpgCoreAdapterError("floor_limits must be a JSON object")
        if not isinstance(rooms_payload, list):
            raise FpgCoreAdapterError("rooms must be a JSON array")

        try:
            request = PreprocessingRequest(
                floor_limits=FloorLimits(
                    max_width=float(limits_payload["max_width"]),
                    max_length=float(limits_payload["max_length"]),
                ),
                aspect_ratio=aspect_ratio,
                rooms=tuple(
                    RequestedRoom(
                        room_type=RoomType(item["room_type"]),
                        id=item.get("id"),
                        name=item.get("name"),
                        requested_size=item.get("requested_size"),
                    )
                    for item in rooms_payload
                ),
            )
            return prepare_generation_input(
                PreprocessingInput(
                    request=request,
                    config=self._required("preprocessing"),
                ),
                mode=self.execution_mode(debug=debug),
            )
        except FpgCoreAdapterError:
            raise
        except Exception as exc:
            raise FpgCoreAdapterError(f"FPG Core preprocessing failed: {exc}") from exc

    def refine_floor_plan(
        self, specification: Any, floor_plan: Any, *, profile: str, debug: bool
    ) -> Any:
        from fpg_core.floor_plan_solver import FloorPlanSolveRequest, generate_floor_plan

        config = getattr(self._required("floor_plan_solver"), profile)
        return generate_floor_plan(
            FloorPlanSolveRequest(
                specification=specification,
                config=config,
                existing_floor_plan=floor_plan,
            ),
            mode=self.execution_mode(debug=debug),
        )

    def post_process_floor_plan(
        self, specification: Any, floor_plan: Any, *, debug: bool
    ) -> Any:
        from copy import deepcopy

        from fpg_core.floor_plan_post_processing import (
            PostProcessingRequest,
            post_process_floor_plan,
        )

        return post_process_floor_plan(
            PostProcessingRequest(
                floor_plan=deepcopy(floor_plan),
                config=self._required("post_processing"),
                specification=specification,
            ),
            mode=self.execution_mode(debug=debug),
        )

    def generate_floor_plan_openings(self, floor_plan: Any, *, debug: bool) -> Any:
        from fpg_core.floor_plan_openings import OpeningGenerationRequest, generate_openings

        return generate_openings(
            OpeningGenerationRequest(floor_plan=floor_plan, config=self._required("openings")),
            mode=self.execution_mode(debug=debug),
        )

    def score_completed_floor_plan(
        self, floor_plan: Any, specification: Any, *, debug: bool
    ) -> Any:
        from fpg_core.floor_plan_scoring import FloorPlanScoringInput, score_floor_plan

        return score_floor_plan(
            FloorPlanScoringInput(
                floor_plan=floor_plan,
                specification=specification,
                config=self._required("floor_plan_scoring"),
            ),
            mode=self.execution_mode(debug=debug),
        )
