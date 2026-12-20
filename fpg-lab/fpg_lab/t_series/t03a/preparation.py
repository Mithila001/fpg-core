"""Prepare T03-A inputs using the trial's own configuration."""

import json
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path

from fpg_core.domain import (
    ConstraintStrength,
    FloorPlanGenerationSpec,
    MatchPolicy,
    RoomType,
    RoomWidthAxis,
)

from fpg_lab.core.serialization import to_jsonable
from fpg_lab.inputs import FloorPlanRequest
from fpg_lab.integrations.fpg_core.adapter import FpgCoreAdapter
from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec

from .settings import read_settings, system_settings, validate_settings

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Prepared:
    specification: FloorPlanGenerationSpec
    size: str
    identity: str

    @property
    def floor(self):
        return self.specification.floor

    @property
    def rooms(self):
        return self.specification.rooms

    @property
    def room_relations(self):
        return self.specification.room_relations


def templates():
    return json.loads((ROOT / "templates.json").read_text(encoding="utf-8"))


def specification_identity(spec, size, settings):
    value = {"specification": to_jsonable(spec), "size": size,
             "settings": settings, "system": system_settings()}
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def prepare(request, hallway_count, settings=None):
    settings = read_settings() if settings is None else settings
    validate_settings(settings)
    bounds = settings["hallway_count"]
    if type(hallway_count) is not int or not bounds["min"] <= hallway_count <= bounds["max"]:
        raise ValueError("Hallway count is outside the configured range")
    size = request.get("size")
    if size not in ("small", "medium", "large"):
        raise ValueError("Select a valid house size")
    data = FloorPlanRequest.model_validate({k: v for k, v in request.items() if k != "size"})
    payload = data.model_dump(mode="json")
    if any(room["room_type"] == "hallway" for room in payload["rooms"]):
        raise ValueError("Select hallway count separately")
    for room in payload["rooms"]:
        room["requested_size"] = size
    document = system_settings()
    config = CoreConfigCodec().validate_for_flow(document, "ma1").config
    references = tuple(
        replace(rule, required=False)
        if rule.source_room_type is RoomType.GARAGE and rule.match_policy is MatchPolicy.OR
        else replace(rule, match_policy=MatchPolicy.OR)
        if rule.source_room_type is RoomType.BATHROOM and RoomType.HALLWAY in rule.target_room_types
        else rule
        for rule in config.preprocessing.room_relations
        if not (rule.strength is ConstraintStrength.HARD
                and rule.source_room_type in (RoomType.KITCHEN, RoomType.DINING_ROOM))
    )
    policy = replace(config.preprocessing, max_hallway_room_count=max(1, hallway_count),
                     room_relations=references)
    config = replace(config, preprocessing=policy)
    spec = FpgCoreAdapter(config).preprocess(payload, debug=True).result.generation_spec
    garage = document["ma1"]["room_sizing"]["special_rooms"]["garage"]
    if any(room.room_type is RoomType.GARAGE for room in spec.rooms):
        if spec.floor.length < garage["minimum_length"]:
            raise ValueError("Selected floor is shorter than the required garage length")
    hall = document["ma1"]["room_sizing"]["special_rooms"]["hallway"]
    rooms = tuple(
        replace(room, size=replace(room.size, min_width=hall["minimum_width"],
                                   max_width=hall["maximum_width"]))
        if room.room_type is RoomType.HALLWAY else
        replace(room, size=replace(room.size, width_axis=RoomWidthAxis.ANY))
        if room.room_type is RoomType.VERANDA else room
        for room in spec.rooms
        if hallway_count or room.room_type is not RoomType.HALLWAY
    )
    retained = {room.id for room in rooms}
    relations = tuple(replace(relation, target_room_ids=tuple(
        target for target in relation.target_room_ids if target in retained))
        for relation in spec.room_relations if relation.source_room_id in retained)
    spec = replace(spec, rooms=rooms, room_relations=relations)
    return Prepared(spec, size, specification_identity(spec, size, settings))
