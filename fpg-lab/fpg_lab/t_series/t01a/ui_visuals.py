"""Trial-local archive, lifecycle and mutation-lineage visualizations."""

from collections import defaultdict

import plotly.graph_objects as go
from nicegui import ui

from fpg_lab.visualization.figures import figure

OUTCOME_COLORS = {
    "new": "#75beff",
    "replaced": "#e9b96e",
    "no_improvement": "#87939e",
    "rejected": "#e68b7e",
    "failed": "#e05258",
    "interrupted": "#ba9fe3",
    "uncommitted": "#ba9fe3",
}


def archive_legend(*, live=False):
    with ui.row().classes("w-full items-center gap-3 flex-wrap"):
        for label, color in (
            ("Empty", "#333333"),
            ("Retained elite", "#357f70"),
            ("New cell", OUTCOME_COLORS["new"]),
            ("Replaced", OUTCOME_COLORS["replaced"]),
        )[:4 if live else 2]:
            with ui.row().classes("items-center gap-1"):
                ui.element("span").style(
                    f"width:10px;height:10px;border-radius:2px;background:{color}"
                )
                ui.label(label).classes("t01a-note")
        ui.label("Score / 100 · outlined = selected").classes("t01a-note")


def _interval(i, n):
    return f"{-1 + 2 * i / n:.2f}…{-1 + 2 * (i + 1) / n:.2f}"


def _axis_label(i, n, *, vertical=False, applicable=True):
    if not applicable:
        return "N/A"
    if n == 3:
        return (("Front", "Middle", "Rear") if vertical else ("Left", "Center", "Right"))[i]
    return _interval(i, n)


def render_layers(container, data, selected, on_select, *, highlight=False):
    """Display every hallway slice of the same archive without a selector."""
    container.clear()
    with container:
        dims = data.get("dimensions")
        if not dims:
            ui.label("Archive dimensions will appear after preprocessing.").classes("t01a-note")
            return
        nx, ny, nh = dims
        applicable = data.get("relative_applicable", True)
        layers = defaultdict(dict)
        for elite in data.get("elites", []):
            x, y, h = elite["cell"]
            layers[h][(x, y)] = elite
        changes = {
            e["evaluation_id"]: e["event"]
            for e in data.get("last_archive_events", [])
        } if highlight else {}
        with ui.element("div").classes("t01a-layers"):
            for h in range(nh):
                layer = layers[h]
                with ui.column().classes("t01a-layer"):
                    with ui.row().classes("w-full items-center justify-between gap-1"):
                        ui.label(f"{h} {'hallway' if h == 1 else 'hallways'}").classes(
                            "font-semibold text-sm"
                        )
                        ui.label(f"{len(layer)}/{nx * ny}").classes("t01a-note tabular-nums")
                    if nx * ny <= 100 and max(nx, ny) <= 10:
                        with ui.element("div").classes("t01a-matrix").style(
                            f"grid-template-columns: minmax(42px, .7fr) repeat({nx}, minmax(0, 1fr))"
                        ):
                            for y in reversed(range(ny)):
                                ui.label(_axis_label(y, ny, vertical=True, applicable=applicable)).classes(
                                    "t01a-matrix-label"
                                )
                                for x in range(nx):
                                    elite = layer.get((x, y))
                                    if elite is None:
                                        ui.button("—").props("flat dense no-caps").classes(
                                            "t01a-cell text-grey-6"
                                        ).disable()
                                        continue
                                    cell = tuple(elite["cell"])
                                    score = elite["score"]
                                    button = ui.button(
                                        f"{score:.1f}",
                                        on_click=lambda _, key=cell: on_select(key),
                                    ).props("unelevated dense no-caps").classes("t01a-cell")
                                    strength = min(1, max(0, score / 100))
                                    button.style(
                                        f"background:hsl(166,42%,{17 + 27 * strength:.1f}%) !important;"
                                        "color:white !important"
                                    )
                                    button.tooltip(
                                        f"Evaluation #{elite['evaluation_id']} · Score {score:.2f}\n"
                                        f"X {_interval(x, nx) if applicable else 'N/A'} · "
                                        f"Y {_interval(y, ny) if applicable else 'N/A'} · {h} hallways"
                                    )
                                    if selected == cell:
                                        button.classes("t01a-cell-selected")
                                    change = changes.get(elite["evaluation_id"])
                                    if change in ("new", "replaced"):
                                        button.classes(f"t01a-cell-{change}")
                            ui.label("").classes("t01a-matrix-label")
                            for x in range(nx):
                                ui.label(_axis_label(x, nx, applicable=applicable)).classes(
                                    "t01a-matrix-label"
                                )
                    else:
                        # Large spatial grids use a chart instead of thousands of widgets.
                        z = [[None] * nx for _ in range(ny)]
                        for (x, y), elite in layer.items():
                            z[y][x] = elite["score"]
                        fig = figure("Archive")
                        fig.add_trace(go.Heatmap(
                            z=z, zmin=0, zmax=100, showscale=False,
                            colorscale=[[0, "#193b34"], [1, "#4b9e88"]],
                            hoverongaps=False, xgap=1, ygap=1,
                            hovertemplate="X bin %{x} · Y bin %{y}<br>Score %{z:.2f}<extra></extra>",
                        ))
                        if selected and selected[2] == h:
                            fig.add_scatter(
                                x=[selected[0]], y=[selected[1]], mode="markers",
                                marker=dict(symbol="square-open", size=13, color="white"),
                                hoverinfo="skip", showlegend=False,
                            )
                        for kind in ("new", "replaced"):
                            cells = [e["cell"] for e in layer.values()
                                     if changes.get(e["evaluation_id"]) == kind]
                            if cells:
                                fig.add_scatter(
                                    x=[c[0] for c in cells], y=[c[1] for c in cells],
                                    mode="markers", marker=dict(symbol="square-open", size=10,
                                    color=OUTCOME_COLORS[kind]), hoverinfo="skip", showlegend=False,
                                )
                        fig.update_layout(title=None, showlegend=False,
                                          margin=dict(l=28, r=10, t=8, b=24))
                        fig.update_xaxes(range=[-.5, nx - .5], dtick=max(1, nx // 5))
                        fig.update_yaxes(range=[-.5, ny - .5], dtick=max(1, ny // 5))
                        plot = ui.plotly(fig).classes("w-full").style("height:220px")

                        def clicked(event, hallway=h, occupied=layer):
                            args = event.args
                            points = args.get("points", []) if isinstance(args, dict) else []
                            if points:
                                point = points[0]
                                x, y = int(point["x"]), int(point["y"])
                                if (x, y) in occupied:
                                    on_select((x, y, hallway))

                        plot.on("plotly_click", clicked)
        ui.label("X: private relative to public (left → right) · Y: front → rear"
                 if applicable else "Relative room positions are not applicable to this request.").classes("t01a-note")


def render_lifecycle(container, data):
    container.clear()
    with container:
        counts = data.get("lifecycle")
        if counts is None:
            ui.label("Source and outcome totals were not recorded for this run."
                     if data.get("version", 1) < 2 else "Waiting for search initialization.").classes("t01a-note")
            return
        evaluated = counts["random_evaluated"] + counts["mutation_evaluated"]
        proposed = counts["random_generated"] + counts["mutation_generated"]
        with ui.grid(columns=2).classes("w-full gap-2"):
            for label, key in (("Random initialization", "random"), ("Elite mutations", "mutation")):
                with ui.column().classes("t01a-metric"):
                    ui.label(label).classes("t01a-note")
                    ui.label(f"{counts[key + '_evaluated']:,}").classes("text-xl font-semibold tabular-nums")
                    ui.label(f"{counts[key + '_generated']:,} proposed").classes("t01a-note")
        ui.label(f"{proposed:,} proposals · {evaluated:,} evaluations started · "
                 f"{data.get('skipped', 0):,} skipped").classes("t01a-note")
        ui.separator()
        for label, key, count in (
            ("New archive cells", "new", counts["new"]),
            ("Elite replacements", "replaced", counts["replaced"]),
            ("No archive improvement", "no_improvement", counts["no_improvement"]),
            ("Rejected", "rejected", data.get("rejected", 0)),
            ("Failed", "failed", data.get("failed", 0)),
            ("Interrupted", "interrupted", data.get("interrupted", 0)),
            ("Uncommitted", "uncommitted", counts["uncommitted"]),
        ):
            with ui.row().classes("w-full justify-between items-center gap-2"):
                ui.label(label).classes("text-sm")
                ui.label(f"{count:,}").classes("font-medium tabular-nums")
            with ui.element("div").style("width:100%;height:5px;background:#363636;border-radius:3px"):
                ui.element("div").style(
                    f"height:100%;width:{100 * count / max(1, evaluated):.3f}%;"
                    f"background:{OUTCOME_COLORS[key]};border-radius:3px"
                )
        ui.label("Outcomes reflect committed batches; current evaluations can be pending.").classes("t01a-note")


def lineage_figure(records):
    """Show actual sampled parents and child outcomes, not inferred relations."""
    fig = figure("Mutation lineage")
    fig.update_layout(
        title=None, showlegend=False, margin=dict(l=6, r=6, t=12, b=12),
        paper_bgcolor="#202020", plot_bgcolor="#202020",
        uirevision="t01a-lineage",
    )
    fig.update_xaxes(visible=False, range=[-.2, 1.4], fixedrange=True)
    fig.update_yaxes(visible=False, fixedrange=True)
    if not records or not any(r.get("source") for r in records):
        fig.add_annotation(
            text="No recorded parent links", x=.5, y=.5,
            xref="paper", yref="paper", showarrow=False,
        )
        return fig
    # Limit the on-screen graph, while the complete lineage remains in observations.
    rows = records[:24]
    parents = list(dict.fromkeys(r.get("parent_evaluation_id") for r in rows))
    parent_y = {
        p: (len(rows) - 1) * (1 - i / max(1, len(parents) - 1))
        if len(parents) > 1 else (len(rows) - 1) / 2
        for i, p in enumerate(parents)
    }
    ys = list(reversed(range(len(rows))))
    xx, yy = [], []
    for row, y in zip(rows, ys, strict=True):
        xx.extend([0, 1, None])
        yy.extend([parent_y[row.get("parent_evaluation_id")], y, None])
    fig.add_scatter(x=xx, y=yy, mode="lines", hoverinfo="skip",
                    line=dict(color="#626970", width=1))
    parent_labels = []
    for p in parents:
        if p is None:
            parent_labels.append("Random initialization")
        else:
            score = next(r.get("parent_score") for r in rows if r.get("parent_evaluation_id") == p)
            parent_labels.append(f"#{p}" + (f" · {score:.1f}" if score is not None else ""))
    fig.add_scatter(
        x=[0] * len(parents), y=[parent_y[p] for p in parents],
        mode="markers+text", text=parent_labels, textposition="top right",
        marker=dict(size=11, color="#aeb9c4"), textfont=dict(size=11),
        hoverinfo="text", cliponaxis=False,
    )
    labels = [
        f"#{r['evaluation_id']}" + (f" · {r['score']:.1f}" if r.get("score") is not None else "")
        for r in rows
    ]
    fig.add_scatter(
        x=[1] * len(rows), y=ys, mode="markers+text", text=labels,
        textposition="middle right", textfont=dict(size=11),
        marker=dict(size=10, color=[OUTCOME_COLORS.get(r.get("outcome"), "#87939e") for r in rows]),
        customdata=[str(r.get("outcome") or "pending").replace("_", " ") for r in rows],
        hovertemplate="%{text}<br>%{customdata}<extra></extra>", cliponaxis=False,
    )
    fig.update_yaxes(range=[-1, max(1, len(rows))])
    return fig
