"""Validated Lab inputs shared by the UI, scripts, and services."""

from __future__ import annotations

from typing import Annotated

from fpg_core.domain import RoomType
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator



class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


PositiveFinite = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]


class FloorLimits(StrictModel):
    max_width: PositiveFinite
    max_length: PositiveFinite


class RequestedRoom(StrictModel):
    room_type: RoomType
    id: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1)
    requested_size: str | None = Field(default=None, min_length=1)


class FloorPlanRequest(StrictModel):
    floor_limits: FloorLimits
    aspect_ratio: PositiveFinite | str
    rooms: list[RequestedRoom] = Field(min_length=1)
