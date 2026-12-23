# Floor-plan canvas

Use [FloorPlanCanvas](floor_plan.py) for editing hints or rendering front-oriented
floor-plan geometry. The [M-series plan view](../../experiments/m_series/plan_view.py)
is the style and interaction reference for plan, opening, repair and evaluation views.

Install the canvas on the page, create the widget, and feed it a serialized
Core floor plan. Pass a run document containing the floor specification,
project units per metre and optional candidate grid when available.

    from infrastructure.visualization.floor_plan import FloorPlanCanvas, floor_plan_payload, install

    install()
    canvas = FloorPlanCanvas()
    canvas.show_geometry(floor_plan_payload(plan, run_document, "Preview", "No plan available"))

Use `canvas.camera("fit")` to fit the plot. Normal interaction includes wheel
zoom, background drag, keyboard panning and Home to fit. Leave coordinates in
project units with x rightward and y increasing toward the back. The renderer
flips the display y-axis and maintains a single scale. Keep room colors and
opening styles consistent. Use the existing grid, labels and plot spacing.

Add supplementary rings and lines through the payload's `overlays` field.
Use `ring` for project coordinates and optional `color`, `dashed`, `label`
and `detail` values. Extend M-series adapters for diagnostic overlays that
depend on the scoring or repair result. Keep experiment computation outside
rendering code. T01A and T02A's archive visualizations and T03A's approximate
footprint editor are references for specialized interaction models.
