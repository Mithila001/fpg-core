"""Trial-local lifecycle and mutation-lineage visualizations."""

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


def render_lifecycle(container, data):
    container.clear()
    with container:
        counts = data.get("lifecycle")
        if counts is None:
            ui.label("Source and outcome totals were not recorded for this run."
                     if data.get("version", 1) < 2 else "No batch telemetry recorded yet.").classes("t01a-note")
            return
        evaluated = counts["random_evaluated"] + counts["mutation_evaluated"]
        proposed = counts["random_generated"] + counts["mutation_generated"]
        with ui.grid(columns=2).classes("w-full gap-2"):
            for label, key in (("Random initialization", "random"), ("Candidate mutations", "mutation")):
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
            score_type = next((r.get("parent_score_type") for r in rows if r.get("parent_evaluation_id") == p), None)
            parent_labels.append(f"#{p}" + (f" · {score:.1f}" if score is not None else "")
                                 + (" critical" if score_type == "critical" else ""))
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
