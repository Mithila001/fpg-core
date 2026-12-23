"""Common presentation defaults for Plotly figures."""

import plotly.graph_objects as go


def figure(title: str, *, geometry: bool = False) -> go.Figure:
    result = go.Figure()
    result.update_layout(
        title=title,
        template="plotly_dark",
        paper_bgcolor="#252526",
        plot_bgcolor="#1e1e1e",
        margin=dict(l=40, r=20, t=50, b=40),
        font=dict(family="sans-serif", color="#d4d4d4"),
        uirevision=title,
        legend=dict(orientation="h", yanchor="top", y=-0.16),
    )
    result.update_xaxes(gridcolor="#3c3c3c", zerolinecolor="#6b6b6b")
    result.update_yaxes(gridcolor="#3c3c3c", zerolinecolor="#6b6b6b")
    if geometry:
        result.update_xaxes(title="X · project units", zeroline=False)
        result.update_yaxes(
            title="Y · project units", scaleanchor="x", scaleratio=1, zeroline=False
        )
    return result
