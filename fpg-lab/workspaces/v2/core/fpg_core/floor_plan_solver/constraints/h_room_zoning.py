"""Hard center-point zoning using the shared normalized grid."""
from ..zoning import zone_column, zone_row


class RoomZoningConstraint:
    key = "room_zoning"
    supports_assumptions = True

    def apply(self, context, settings):
        if not settings.get("enabled", True):
            return
        rules = {rule["room_type"]: set(rule["prohibited"]) for rule in settings["rules"]}
        model = context.model
        for room in context.room_variables.values():
            prohibited = rules.get(room.room.room_type.value, set()).copy()
            x, y = 3 * (2 * room.x + room.width), 3 * (2 * room.y + room.length)
            width, length = 2 * context.problem.floor.width, 2 * context.problem.floor.length
            # Whole edge rows/columns need no reification. Internal cells use
            # a disjunction of the four outside half-planes.
            for cells, expression, limit, edge in (
                (zone_row(0), y, length, 0), (zone_row(2), y, length, 2),
                (zone_column(0), x, width, 0), (zone_column(2), x, width, 2),
            ):
                if cells <= prohibited:
                    constraint = model.Add(expression >= limit if edge == 0 else expression < 2 * limit)
                    context.require(constraint).OnlyEnforceIf(room.present)
                    prohibited -= cells
            comparisons = {}
            for cell in prohibited:
                col, row = cell % 3, cell // 3
                alternatives = []
                for axis, expression, bound, lower, possible in (
                    ("x", x, col * width, True, col > 0),
                    ("x", x, (col + 1) * width, False, col < 2),
                    ("y", y, row * length, True, row > 0),
                    ("y", y, (row + 1) * length, False, row < 2),
                ):
                    if not possible:
                        continue
                    key = (axis, bound, lower)
                    if key not in comparisons:
                        literal = model.NewBoolVar(context.new_name("zone_outside"))
                        model.Add(expression < bound if lower else expression >= bound).OnlyEnforceIf(literal)
                        comparisons[key] = literal
                    literal = comparisons[key]
                    alternatives.append(literal)
                context.require(model.AddBoolOr(alternatives)).OnlyEnforceIf(room.present)
