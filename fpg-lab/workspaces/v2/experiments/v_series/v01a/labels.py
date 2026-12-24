"""Interior label regions for the 3D viewer."""

from itertools import combinations

from shapely.geometry import Polygon, box


def label_regions(ring, units, *, holes=()):
    polygon = Polygon(ring, holes)
    # Leave clearance beyond the wall's half thickness.
    interior = polygon.buffer(-0.15 * units, join_style=2)
    regions = []
    parts = [interior] if interior.geom_type == "Polygon" else interior.geoms
    for part in parts:
        if part.is_empty or part.geom_type != "Polygon":
            continue
        vertices = list(part.exterior.coords)
        xs = sorted({x for x, _ in vertices})
        ys = sorted({y for _, y in vertices})
        for left, right in combinations(xs, 2):
            for bottom, top in combinations(ys, 2):
                if part.covers(box(left, bottom, right, top)):
                    regions.append([left, bottom, right, top])
        if not regions:
            # Non-orthogonal polygons: try a small interior square.
            point = part.representative_point()
            radius = point.distance(part.boundary) / 2
            if radius > 0:
                regions.append([point.x-radius, point.y-radius,
                                point.x+radius, point.y+radius])
    return {"area": polygon.area / units**2, "regions": regions}
