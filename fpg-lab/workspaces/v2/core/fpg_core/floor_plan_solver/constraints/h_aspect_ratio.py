from __future__ import annotations

from collections.abc import Mapping

from ...domain import RoomType
from ..exceptions import InvalidProfileError
from ..model import ModelContext
from .base import ConstraintSettings, require_room_type_keys, require_room_types
from .exposure import exposure_literal


class AspectRatioConstraint:
    key = "aspect_ratio"
    supports_assumptions = True

    def apply(
        self,
        context: ModelContext,
        settings: ConstraintSettings,
    ) -> None:
        default_min = float(settings.get("min_ratio", 0.35))
        default_max = float(settings.get("max_ratio", 2.85))
        precision = int(settings.get("precision", 1000))
        if precision < 1:
            raise InvalidProfileError("aspect_ratio.precision must be positive")
        if default_min <= 0 or default_max < default_min:
            raise InvalidProfileError("Invalid default aspect-ratio range")

        hallway_types = set(
            require_room_types(
                settings.get("hallway_room_types", (RoomType.HALLWAY,)),
                "aspect_ratio.hallway_room_types",
            )
        )
        excluded = set(
            require_room_types(
                settings.get("excluded_room_types", ()),
                "aspect_ratio.excluded_room_types",
            )
        )
        special = settings.get("special_dimensions")
        excluded_room_types = excluded | hallway_types
        if special is not None:
            excluded_room_types.add(RoomType.VERANDA)

        raw_overrides = settings.get("overrides", {})
        overrides = raw_overrides if isinstance(raw_overrides, Mapping) else {}
        require_room_type_keys(overrides, "aspect_ratio.overrides")

        for variables in context.room_variables.values():
            room_type = variables.room.room_type
            if room_type in excluded_room_types:
                continue

            min_ratio = default_min
            max_ratio = default_max
            raw_override = overrides.get(room_type)
            if isinstance(raw_override, Mapping):
                min_ratio = float(raw_override.get("min_ratio", min_ratio))
                max_ratio = float(raw_override.get("max_ratio", max_ratio))

            if min_ratio <= 0 or max_ratio < min_ratio:
                raise InvalidProfileError(
                    f"Invalid aspect-ratio range for room type '{room_type.value}'"
                )

            min_scaled = int(round(min_ratio * precision))
            max_scaled = int(round(max_ratio * precision))
            context.require(
                context.model.Add(variables.width * precision >= variables.length * min_scaled)
            ).OnlyEnforceIf(variables.present)
            context.require(
                context.model.Add(variables.width * precision <= variables.length * max_scaled)
            ).OnlyEnforceIf(variables.present)

        if special is None:
            return
        minimum_length = context.problem.scale.minimum_length(special["garage_minimum_length"])
        ratio = special["veranda_ratio"]
        low = round(ratio["min_ratio"] * precision)
        high = round(ratio["max_ratio"] * precision)
        for room in context.room_variables.values():
            if room.room.room_type is RoomType.GARAGE:
                context.require(context.model.Add(room.length >= minimum_length)).OnlyEnforceIf(room.present)
            if room.room.room_type is not RoomType.VERANDA:
                continue
            horizontal = context.model.NewBoolVar(context.new_name("veranda_horizontal"))
            if special.get("side_exposure"):
                context.require(context.model.AddBoolOr([
                    exposure_literal(context, room, "left"),
                    exposure_literal(context, room, "right"),
                ])).OnlyEnforceIf([room.present, horizontal.Not()])
            for long_side, short_side, orientation in (
                (room.width, room.length, horizontal),
                (room.length, room.width, horizontal.Not()),
            ):
                context.require(context.model.Add(long_side * precision >= short_side * low)).OnlyEnforceIf(
                    [room.present, orientation])
                context.require(context.model.Add(long_side * precision <= short_side * high)).OnlyEnforceIf(
                    [room.present, orientation])
