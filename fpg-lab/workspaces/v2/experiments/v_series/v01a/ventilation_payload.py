"""Serialize Core ventilation results for V-01-A's viewer overlay."""

from fpg_core.domain import RoomType
from fpg_core.floor_plan_ventilation import NodeKind
from shapely.geometry import Point as ShapePoint, Polygon as ShapePolygon
from math import hypot

_SCALES = {
    "overall_score": (0.0, 100.0, "score / 100", True),
    "directional_score": (0.0, 100.0, "score / 100", True),
    "worst_direction_score": (0.0, 100.0, "score / 100", True),
    "directional_reliability": (0.0, 100.0, "%", True),
    "age_based_ach": (0.0, 10.0, "ACH", True),
    "mean_air_age_s": (0.0, 1800.0, "s", False),
    "total_ach": (0.0, 10.0, "ACH", True),
    "direct_outdoor_ach": (0.0, 10.0, "ACH", True),
}
_METRIC_LABELS = {
    "overall_score": "Overall room ventilation score",
    "directional_score": "Directional ventilation score",
    "worst_direction_score": "Worst-direction ventilation score",
    "directional_reliability": "Directional reliability",
    "age_based_ach": "Age-based air changes",
    "mean_air_age_s": "Mean air age",
    "total_ach": "Total air changes",
    "direct_outdoor_ach": "Direct outdoor air changes",
}


def _value(metric, evaluation_room, aggregate, direction):
    if metric == "overall_score":
        return (evaluation_room.score, False) if evaluation_room and evaluation_room.eligible else (None, False)
    if metric == "directional_score":
        if not evaluation_room or not evaluation_room.eligible:
            return None, False
        if direction == "all":
            return evaluation_room.weighted_mean_directional_score, False
        item = next((item for item in evaluation_room.directional_scores
                     if item.wind_direction.value == direction), None)
        return (item.score, False) if item else (None, False)
    if metric == "worst_direction_score":
        return (evaluation_room.worst_direction_score, False) if evaluation_room and evaluation_room.eligible else (None, False)
    if metric == "directional_reliability":
        if not evaluation_room or not evaluation_room.eligible:
            return None, False
        return evaluation_room.reliability_score, False

    key = metric
    if direction == "all":
        summary = dict(aggregate.metric_summaries).get(key) if aggregate else None
        return (
            summary.weighted_mean if summary else None,
            bool(summary and summary.weighted_mean_unbounded),
        )
    directional = next((item for item in aggregate.directional_metrics
                        if item.wind_direction.value == direction), None) if aggregate else None
    physical = directional.metrics if directional else None
    if metric in ("mean_air_age_s", "age_based_ach") and physical is not None and physical.air_age_status.value == "failed":
        return None, False
    if metric == "mean_air_age_s" and physical is not None and physical.air_age_status.value == "stagnant":
        return None, True
    return (getattr(physical, key, None), False) if physical else (None, False)


def _metric_status(metric, evaluation_room, aggregate, direction):
    architectural = metric in (
        "overall_score", "directional_score", "worst_direction_score",
        "directional_reliability",
    )
    if architectural:
        if evaluation_room is None or not evaluation_room.eligible:
            return "excluded"
        if direction == "all" or metric != "directional_score":
            return "complete" if evaluation_room.complete else "incomplete"
        item = next((item for item in evaluation_room.directional_scores
                     if item.wind_direction.value == direction), None)
        return item.direction_status.value if item else "unavailable"
    if direction == "all":
        summary = dict(aggregate.metric_summaries).get(metric) if aggregate else None
        return summary.status.value if summary else "unavailable"
    directional = next((item for item in aggregate.directional_metrics
                        if item.wind_direction.value == direction), None) if aggregate else None
    if directional is None or directional.metrics is None:
        return "unavailable"
    if metric in ("mean_air_age_s", "age_based_ach"):
        return directional.metrics.air_age_status.value
    return directional.metrics.metric_status.value


def ventilation_overlay_payload(
    evaluation,
    plan,
    *,
    metric="age_based_ach",
    direction="all",
    selected_room_id=None,
    selected_section_id=None,
):
    """Build compact, JSON-safe volume and signed connection data from Core results."""
    analysis = evaluation.analysis
    if analysis is None:
        return None
    if metric not in _SCALES:
        raise ValueError(f"Unsupported ventilation metric: {metric}")
    if direction != "all" and direction not in {item.wind_direction.value for item in analysis.directions}:
        raise ValueError(f"Unsupported wind direction: {direction}")

    names = {str(room.id): room.name for room in plan.rooms}
    score_by_room = {str(room.room_id): room for room in evaluation.rooms}
    aggregate_by_room = {str(room.room_id): room for room in analysis.rooms}
    section_by_node = {item.node_id: item for item in analysis.hallway_sections}
    volumes = []
    for node in analysis.prepared_network.nodes:
        if (node.kind not in (NodeKind.ROOM, NodeKind.HALLWAY_SECTION)
                or node.geometry is None or node.room_type is RoomType.GARAGE):
            continue
        room_id = str(node.room_id) if node.room_id is not None else node.id
        polygon = ShapePolygon([(point.x, point.y) for point in node.geometry.points])
        inset = polygon.buffer(-0.02 * analysis.prepared_network.project_units_per_meter)
        if not inset.is_empty and inset.geom_type == "Polygon":
            polygon = inset
        aggregate = section_by_node.get(node.id) if node.kind is NodeKind.HALLWAY_SECTION else aggregate_by_room.get(room_id)
        scored = score_by_room.get(room_id) if node.kind is NodeKind.ROOM else None
        value, unbounded = _value(metric, scored, aggregate, direction)
        metric_status = _metric_status(metric, scored, aggregate, direction)
        ring = [[float(x), float(y)] for x, y in list(polygon.exterior.coords)[:-1]]
        display_name = names.get(room_id, room_id)
        if node.kind is NodeKind.HALLWAY_SECTION:
            display_name += f" · section {(node.section_index or 0) + 1}"
        volumes.append({
            "id": node.id,
            "room_id": room_id,
            "section_index": node.section_index,
            "room_type": node.room_type.value if node.room_type else "hallway",
            "ring": ring,
            "centroid": [float(polygon.centroid.x), float(polygon.centroid.y)],
            "display_name": display_name,
            "value": value,
            "unbounded": unbounded,
            "metric_status": metric_status,
            "excluded": metric_status == "excluded",
            "label": f"{display_name} · " + ("∞" if unbounded else "—" if value is None else f"{value:.1f}")
                      + (" · partial" if metric_status in ("partial", "incomplete") else ""),
            "selected": (str(selected_section_id) == node.id if node.kind is NodeKind.HALLWAY_SECTION
                         else str(selected_room_id) == room_id and not selected_section_id),
            "show_label": True,
        })

    # Visual continuity is independent of the selected wind direction.
    # Use only actual internal network passages, never shared solid walls.
    volume_ids = {volume["id"] for volume in volumes
                  if volume["value"] is not None or volume["unbounded"]}
    blends = []
    for connection in analysis.prepared_network.connections:
        if (connection.start_node_id not in volume_ids
                or connection.end_node_id not in volume_ids
                or connection.geometry is None
                or connection.category.value not in (
                    "internal_door", "bathroom_door", "attached_bathroom_door",
                    "cased_opening", "virtual_hallway_passage")
                or connection.availability_factor <= 0):
            continue
        first, second = connection.geometry
        blends.append({
            "start_id": connection.start_node_id,
            "end_id": connection.end_node_id,
            "start": [float(first.x), float(first.y)],
            "end": [float(second.x), float(second.y)],
            "height_m": float(connection.height_m),
            "strength": float(connection.availability_factor),
        })

    flows = []
    if direction != "all":
        directional = next(item for item in analysis.directions if item.wind_direction.value == direction)
        physical = directional.physical_metrics
        if physical is not None and directional.status.value == "complete":
            connection_by_id = {item.id: item for item in analysis.prepared_network.connections}
            node_by_id = analysis.prepared_network.node_by_id()

            def center(node_id):
                node = node_by_id[node_id]
                if node.geometry is None:
                    return None
                points = node.geometry.points
                return [
                    sum(point.x for point in points) / len(points),
                    sum(point.y for point in points) / len(points),
                ]

            def opening_normal(first, second, source_id, target_id):
                dx, dy = second.x - first.x, second.y - first.y
                length = hypot(dx, dy)
                if not length:
                    return None
                nx, ny = -dy / length, dx / length
                mx, my = (first.x + second.x) / 2, (first.y + second.y) / 2
                epsilon = min(length * 0.01, 0.01 * analysis.prepared_network.project_units_per_meter)
                plus = ShapePoint(mx + nx * epsilon, my + ny * epsilon)
                minus = ShapePoint(mx - nx * epsilon, my - ny * epsilon)
                for node_id, sign in ((target_id, 1), (source_id, -1)):
                    geometry = node_by_id[node_id].geometry
                    if geometry is None:
                        continue
                    shape = ShapePolygon([(point.x, point.y) for point in geometry.points])
                    on_plus, on_minus = shape.covers(plus), shape.covers(minus)
                    if on_plus != on_minus:
                        factor = sign if on_plus else -sign
                        return [nx * factor, ny * factor]
                source, target = center(source_id), center(target_id)
                if source is not None and target is not None:
                    dot = nx * (target[0] - source[0]) + ny * (target[1] - source[1])
                    if abs(dot) > 1e-9:
                        return [nx, ny] if dot > 0 else [-nx, -ny]
                return None

            for flow in physical.airflows:
                connection = connection_by_id.get(flow.connection_id)
                if connection is None or connection.geometry is None:
                    continue
                first, second = connection.geometry
                flows.append({
                    "id": connection.id,
                    "opening_id": flow.opening_id,
                    "category": connection.category.value,
                    "virtual": flow.is_virtual,
                    "source_id": flow.source_node_id,
                    "target_id": flow.target_node_id,
                    "source_exterior": node_by_id[flow.source_node_id].kind is NodeKind.EXTERIOR,
                    "target_exterior": node_by_id[flow.target_node_id].kind is NodeKind.EXTERIOR,
                    "source_center": center(flow.source_node_id),
                    "target_center": center(flow.target_node_id),
                    "orientation": connection.orientation.value if connection.orientation else None,
                    "opening_normal": opening_normal(first, second, flow.source_node_id, flow.target_node_id),
                    "start": [float(first.x), float(first.y)],
                    "end": [float(second.x), float(second.y)],
                    "airflow_m3_s": float(flow.airflow_m3_s),
                })
    minimum, maximum, unit, higher_is_better = _SCALES[metric]
    if metric == "overall_score":
        interpretation = "aggregate room score"
    elif metric == "worst_direction_score":
        interpretation = "worst direction"
    elif metric == "directional_reliability":
        interpretation = "aggregate reliability"
    elif metric == "directional_score" and direction == "all":
        interpretation = "aggregate weighted directional mean"
    else:
        interpretation = "aggregate" if direction == "all" else "selected direction"
    return {
        "metric": metric,
        "metric_label": _METRIC_LABELS[metric],
        "direction": direction,
        "direction_label": "All directions" if direction == "all" else direction.replace("_", " ").title(),
        "interpretation": interpretation,
        "min": minimum,
        "max": maximum,
        "unit": unit,
        "higher_is_better": higher_is_better,
        "analysis_status": analysis.status.value,
        "scenario": analysis.scenario.value,
        "ceiling_height_m": (analysis.prepared_network.preparation_config.ceiling_height_m
                             if analysis.prepared_network.preparation_config is not None else None),
        "volumes": volumes,
        "blends": blends,
        "flows": flows,
        "selected_room_id": None if selected_room_id is None else str(selected_room_id),
        "selected_section_id": None if selected_section_id is None else str(selected_section_id),
    }


__all__ = ["ventilation_overlay_payload"]
