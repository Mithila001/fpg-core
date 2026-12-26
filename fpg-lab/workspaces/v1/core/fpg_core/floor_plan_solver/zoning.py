"""Normalized 3 by 3 floor zoning, indexed from front-left to back-right."""

GRID_SIZE = 3
ALL_ZONES = frozenset(range(9))


def zone_cell(column: int, row: int) -> int:
    """Return a cell index; row zero is the front and column zero the left."""
    if type(column) is not int or type(row) is not int or not (0 <= column < 3 and 0 <= row < 3):
        raise ValueError("zone column and row must be integers in 0..2")
    return row * 3 + column


def zone_row(row: int) -> frozenset[int]:
    return frozenset(zone_cell(column, row) for column in range(3))


def zone_column(column: int) -> frozenset[int]:
    return frozenset(zone_cell(column, row) for row in range(3))
