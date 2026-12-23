"""Plotly views owned by T02A using the shared room palette."""
import math
import plotly.graph_objects as go

from fpg_lab.ui.figures import figure
from infrastructure.figures import ROOM_COLORS


def layout_figure(manifest, record=None, *, hints=False, route_index=0):
    fig = figure("Snapped hint map" if hints else "Decoded rectangle layout",geometry=True)
    floor = manifest.get("floor")
    if not floor:
        return fig
    w,h = floor["width"],floor["length"]
    fig.add_shape(type="rect",x0=0,y0=0,x1=w,y1=h,
                  line=dict(color="#ccc",dash="dash",width=2))
    fig.add_annotation(x=w/2,y=0,yshift=-16,text="Front",showarrow=False)
    if record is None:
        fig.update_xaxes(range=[-5,w+5])
        fig.update_yaxes(range=[-5,h+5])
        return fig
    rs = record["rectangles"]
    for r in rs:
        x,y,a,b = r["x"],r["y"],r["width"],r["length"]
        color = ROOM_COLORS.get(r["room_type"],"#b0b0b0")
        if not hints:
            fig.add_trace(go.Scatter(x=[x,x+a,x+a,x,x],y=[y,y,y+b,y+b,y],
                fill="toself",fillcolor=color,opacity=.65,line=dict(color=color,width=2),
                mode="lines",showlegend=False,name=r["room_id"],
                hovertemplate=f'{r["room_id"]}<br>{a} × {b} units<extra></extra>'))
            fig.add_annotation(x=x+a/2,y=y+b/2,text=r["room_id"],font=dict(size=10),
                               showarrow=False)
    if hints:
        grid = manifest.get("grid",{})
        for x in grid.get("x_positions",[]):
            fig.add_shape(type="line",x0=x,x1=x,y0=0,y1=h,line=dict(color="#3c3c3c",width=1),layer="below")
        for y in grid.get("y_positions",[]):
            fig.add_shape(type="line",x0=0,x1=w,y0=y,y1=y,line=dict(color="#3c3c3c",width=1),layer="below")
        kinds = {r["room_id"]:r["room_type"] for r in rs}
        for p in record["snapping"]:
            x,y=p["center"]
            fig.add_trace(go.Scatter(x=[x,p["x"]],y=[y,p["y"]],mode="lines",
                line=dict(dash="dot",color="#ddd"),showlegend=False,hoverinfo="skip"))
        for original in (True,False):
            pts = record["snapping"]
            fig.add_trace(go.Scatter(x=[p["center"][0] if original else p["x"] for p in pts],
                y=[p["center"][1] if original else p["y"] for p in pts],
                mode="markers" if original else "markers+text",
                text=None if original else [p["room_id"] for p in pts],textposition="top center",
                marker=dict(size=9 if original else 12,symbol="circle-open" if original else "circle",
                    color=[ROOM_COLORS.get(kinds[p["room_id"]],"#aaa") for p in pts]),
                name="Original center" if original else "Snapped point",
                customdata=[p["distance"] for p in pts],
                hovertemplate="(%{x}, %{y})<br>Snap: %{customdata:.2f} units<extra></extra>"))
    else:
        circ = record["scores"].get("circulation")
        if circ:
            contacts = circ["contacts"]
            fig.add_trace(go.Scatter(x=[p["point"][0] for p in contacts],y=[p["point"][1] for p in contacts],
                mode="markers",marker=dict(color="#ffca66",size=8),name="Potential crossing",
                text=[" / ".join(p["rooms"]) for p in contacts],hovertemplate="%{text}<extra></extra>"))
            routes = circ["routes"]
            if routes and 0<=route_index<len(routes):
                route = routes[route_index]
                if route["reachable"]:
                    fig.add_trace(go.Scatter(x=[p[0] for p in route["points"]],y=[p[1] for p in route["points"]],
                        mode="lines+markers",line=dict(color="#4ec9b0",width=4),
                        marker=dict(size=6),name="Selected route"))
    xmax=max(w,max(r["x"]+r["width"] for r in rs))
    ymax=max(h,max(r["y"]+r["length"] for r in rs))
    fig.update_xaxes(range=[-5,xmax+5])
    fig.update_yaxes(range=[-5,ymax+5])
    return fig


def archive_figure(data):
    fig = figure("Archive cells")
    capacity = data.get("capacity",0)
    if capacity:
        columns = math.ceil(math.sqrt(capacity))
        rows = math.ceil(capacity/columns)
        z = [[None if y*columns+x>=capacity else -1 for x in range(columns)] for y in range(rows)]
        custom = [[None for x in range(columns)] for y in range(rows)]
        for e in data["elites"]:
            y,x=divmod(e["cell"],columns)
            z[y][x]=e["score"]
            custom[y][x]=e["evaluation_id"]
        fig.add_trace(go.Heatmap(z=z,customdata=custom,zmin=-1,zmax=100,
            colorscale=[[0,"#153f77"],[.009,"#153f77"],[.01,"#9b5a32"],[.50,"#e2a64a"],
                        [.505,"#4ca3e0"],[.75,"#4ec9b0"],[1,"#69d57a"]],
            colorbar=dict(title="Score",tickvals=[0,25,50,75,100]),
            hovertemplate="Cell (%{x}, %{y})<br>Score: %{z:.2f}<br>Evaluation: %{customdata}<extra></extra>"))
        fig.update_yaxes(autorange="reversed",scaleanchor="x")
        fig.update_xaxes(title="Flattened cell column",dtick=max(1,columns//10))
        fig.update_yaxes(title="Flattened cell row")
    return fig


def parallel_figure(data):
    fig = figure("Archive diversity")
    rows = data.get("elites",[])
    if rows:
        dims=[dict(label=a["label"],values=[e["archive_measures"][i] for e in rows],
                   range=a["range"]) for i,a in enumerate(data["axes"]) if a["applicable"]]
        dims.append(dict(label="Score",values=[e["score"] for e in rows],range=[0,100]))
        fig.add_trace(go.Parcoords(dimensions=dims,line=dict(color=[e["score"] for e in rows],
            colorscale="Viridis",cmin=0,cmax=100,showscale=True,colorbar=dict(title="Score"))))
        fig.update_layout(margin=dict(l=65,r=65,t=75,b=45))
    return fig


def progress_figure(data):
    fig = figure("Search progress")
    history=data.get("history",[])
    x=[r["evaluated"] for r in history]
    fig.add_scatter(x=x,y=[r["best_score"] for r in history],mode="lines",name="Best score")
    fig.add_scatter(x=x,y=[100*r["coverage"] for r in history],mode="lines",name="Archive coverage (%)")
    cap=data.get("capacity") or 1
    fig.add_scatter(x=x,y=[100*r.get("passing_cells",0)/cap for r in history],
                    mode="lines",name="Passing coverage (%)")
    fig.add_hline(y=50,line_dash="dash",line_color="#e2a64a",
                  annotation_text="Critical pass threshold")
    fig.update_yaxes(range=[0,100])
    fig.update_xaxes(title="Evaluations")
    return fig
