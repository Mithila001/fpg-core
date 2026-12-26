"""Visualize the recorded hint footprints and evaluation findings."""

import plotly.graph_objects as go
from shapely.geometry import LineString, Point

from fpg_lab.ui.figures import figure
from infrastructure import figures


def evaluation_figure(saved, view):
    result = saved["result"]
    floor = saved["specification"]["floor"]
    chart = figure(view, geometry=True)
    chart.update_layout(dragmode="pan", showlegend=False, margin=dict(l=35, r=20, t=35, b=35))
    chart.update_xaxes(range=[-5, floor["width"] + 5], constrain="range")
    chart.update_yaxes(range=[-5, floor["length"] + 5], scaleanchor="x", scaleratio=1)
    chart.add_shape(type="rect", x0=0, y0=0, x1=floor["width"], y1=floor["length"],
                    line=dict(color="#cad5e0", width=2))
    footprints = result.get("footprints", [])
    positions = {room["room_id"]: room["center"] for room in footprints}
    occupancy = {item["room_id"]: item for item in result["evaluators"]["occupancy"]["details"]}
    clearance = {item["room_id"] for item in result["evaluators"]["clearance"]["details"]["findings"]}
    traffic = result["evaluators"]["traffic"]["details"]
    for room in footprints:
        axis = room["axis"]
        geometry = Point(axis[0]) if len(axis) == 1 else LineString(axis)
        shape = geometry.buffer(room["radius"], quad_segs=16)
        x, y = shape.exterior.xy
        color = figures.color(room["room_type"])
        suffix = ""
        if view == "Clearance" and room["room_id"] in clearance:
            color, suffix = "#ef6b73", "<br>Clearance finding"
        if view == "Occupancy & distribution" and room["room_id"] in occupancy:
            item = occupancy[room["room_id"]]
            color = "#ef6b73" if item["score"] < 99.9 else "#60c5a8"
            suffix = f'<br>Overlap {item["overlap"]:.0%}<br>Overflow {item["overflow"]:.0%}'
        if view == "Circulation & traffic" and room["room_id"] in traffic:
            classification = traffic[room["room_id"]]["classification"]
            color = {"public": "#60b5ed", "private": "#c69aee", "mixed": "#f3ad60", "unused": "#8795a0"}[classification]
            suffix = f"<br>Traffic: {classification}"
        chart.add_trace(go.Scatter(x=list(x), y=list(y), mode="lines", fill="toself",
                                   line=dict(color=color, width=2), opacity=0.65,
                                   hovertemplate=room["room_id"] + suffix + "<extra></extra>"))
        chart.add_trace(go.Scatter(x=[room["center"][0]], y=[room["center"][1]],
                                   mode="text", text=[room["room_id"]], hoverinfo="skip"))
    if view == "Adjacency":
        for item in result["evaluators"]["adjacency"]["details"]:
            for target in item["targets"]:
                if item["room_id"] in positions and target in positions:
                    a, b = positions[item["room_id"]], positions[target]
                    chart.add_trace(go.Scatter(x=[a[0], b[0]], y=[a[1], b[1]], mode="lines",
                                               line=dict(color="#f4b860", width=2, dash="dash"),
                                               hovertemplate=f'Adjacency opportunity {item["score"]:.1f}<extra></extra>'))
    if view == "Circulation & traffic":
        for route in result["evaluators"]["circulation"]["details"]["routes"]:
            path = route.get("path")
            if not path:
                continue
            points = [positions[room] for room in path["rooms"] if room in positions]
            if len(points) >= 2:
                chart.add_trace(go.Scatter(x=[p[0] for p in points], y=[p[1] for p in points], mode="lines",
                                           line=dict(color="#65c6ff" if route["traffic"] == "public" else "#d1a5ff", width=2),
                                           hovertemplate=f'{route["source"]} to {route["target"]}: {route["score"]:.1f}<extra></extra>'))
    return chart
