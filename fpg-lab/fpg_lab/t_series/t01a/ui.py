"""T01A setup and saved run workspace."""

from __future__ import annotations

import importlib.util
import json
import re
from collections import deque
from copy import deepcopy
from itertools import islice

import plotly.graph_objects as go
from nicegui import ui

from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService, SystemConfigurationService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization.figures import candidate_map, figure, floor_plan

from . import storage
from .config import Settings


def _score(value):
    return "—" if value is None else f"{value:.2f}"


def _title(value):
    return str(value or "").replace("_", " ").capitalize()


def _metric(label, initial="—"):
    with ui.column().classes("t01a-metric"):
        ui.label(label).classes("text-xs lab-muted")
        return ui.label(initial).classes("text-xl font-semibold tabular-nums")


def _field(widget):
    return widget.props("outlined dense").classes("w-full")


def _styles():
    ui.add_css("""
        .t01a-section { font-size: 16px; font-weight: 600; color: #e4e4e4; }
        .t01a-note { font-size: 12px; color: #aaa; line-height: 1.45; }
        .t01a-setup { grid-template-columns: minmax(0, 1fr) minmax(320px, 420px); }
        .t01a-metric { background: #1e1e1e; border: 1px solid #404040;
            border-radius: 6px; padding: 9px 12px; gap: 2px; min-width: 0; }
        .t01a-metric .nicegui-label { overflow-wrap: anywhere; }
        .t01a-panel { background: #202020; border: 1px solid #404040;
            border-radius: 6px; padding: 12px; min-width: 0; gap: 8px; }
        .t01a-split { display: grid; width: 100%; min-width: 0;
            grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 12px; align-items: stretch; }
        .t01a-plot { width: 100%; min-width: 0; height: clamp(380px, 54vh, 620px); }
        .t01a-archive-plot { width: 100%; min-width: 0; height: clamp(310px, 42vh, 480px); }
        .t01a-history { width: 100%; min-width: 0; height: 260px; }
        .t01a-run-row { width: 100%; padding: 8px 10px; border-bottom: 1px solid #3c3c3c;
            gap: 8px; align-items: center; justify-content: space-between; }
        .t01a-run-row:hover { background: #303030; }
        .t01a-cell { min-width: 0; min-height: 58px; font-variant-numeric: tabular-nums;
            border: 1px solid #4a4a4a; border-radius: 4px; }
        .t01a-cell.q-btn--disabled { opacity: 1 !important; }
        .t01a-cell-selected { outline: 2px solid #e2e8f0; outline-offset: -3px; }
        .t01a-matrix { display: grid; width: 100%; gap: 4px; }
        .t01a-matrix-label { color: #aaa; font-size: 11px; line-height: 1.2; text-align: center;
            align-self: center; overflow-wrap: anywhere; }
        .t01a-view .lab-result-view-switch .q-btn { padding: 7px 12px; }
        .t01a-view .lab-result-sidebar { gap: 12px; }
        .t01a-view .lab-result-pane { gap: 12px; padding: 12px; }
        @media (max-width: 1250px) { .t01a-split { grid-template-columns: 1fr; } }
        @media (max-width: 850px) { .t01a-setup { grid-template-columns: 1fr; } }
    """)


def _chart(title, *, geometry=False):
    fig = figure(title, geometry=geometry)
    fig.update_layout(
        title=None, paper_bgcolor="#202020", plot_bgcolor="#191919",
        margin=dict(l=48, r=20, t=15, b=48),
        font=dict(size=12, color="#d4d4d4"),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
    )
    return fig


def _history_chart(history, keys, *, coverage=False, score=False):
    fig = _chart("Coverage" if coverage else "Candidate quality" if score else "QD score")
    colors = {"best_score": "#75beff", "mean_score": "#b99bed",
              "qd_score": "#4ec9b0", "coverage": "#b99bed"}
    for key in keys:
        fig.add_scatter(
            x=[h["evaluated"] for h in history],
            y=[h.get(key) for h in history],
            mode="lines", name=_title(key),
            line=dict(color=colors[key], width=2),
        )
    fig.update_xaxes(title="Evaluations", rangemode="tozero")
    if coverage:
        fig.update_yaxes(range=[0, 1], tickformat=".0%")
    elif score:
        fig.update_yaxes(range=[0, 100])
    else:
        fig.update_yaxes(rangemode="tozero")
    if not history:
        fig.add_annotation(text="Waiting for the first committed batch", x=.5, y=.5,
                           xref="paper", yref="paper", showarrow=False)
    fig.update_layout(showlegend=len(keys) > 1, margin=dict(t=35 if len(keys) > 1 else 15))
    return fig


def _cell_label(cell):
    return f"X{cell[0] + 1} · Y{cell[1] + 1} · H{cell[2]}"



async def setup_page(runtime):
    shell("T-01-A · Quality-Diversity Candidate Search", compact=True, back_link="/")
    _styles()
    available = importlib.util.find_spec("ribs") is not None
    if not available:
        ui.label(
            "Install the trial dependencies: python -m pip install -r fpg_lab/t_series/t01a/requirements.txt"
        ).classes("text-orange-300")
    try:
        profiles, templates = await db_call(
            runtime,
            lambda session: (
                [
                    row_document(r)
                    for r in SystemConfigurationService(session, runtime.codec).list(
                        limit=500, offset=0
                    )[0]
                ],
                [
                    row_document(r)
                    for r in FloorPlanTemplateService(session).list(limit=500, offset=0)[0]
                ],
            ),
        )
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    with ui.element("div").classes("lab-setup-grid t01a-setup"):
        with ui.column().classes("lab-setup-main"):
            ui.label("Experiment input").classes("t01a-section")
            ui.label("Select a saved configuration and template. Edits apply only to this run.").classes("t01a-note")
            profile = _field(ui.select(
                {r["id"]: r["name"] for r in profiles},
                value=next((r["id"] for r in profiles if r["is_active"]), None),
                label="Configuration profile",
            ))
            default = next(
                (r for r in templates if r["name"] == "Full Template (Default)"),
                templates[0] if templates else None,
            )

            def select_template(event):
                selected = next((r for r in templates if r["id"] == event.value), None)
                if selected:
                    request.set_value(json.dumps(selected["template_data"], indent=2))

            template = _field(ui.select(
                {r["id"]: r["name"] for r in templates},
                value=default["id"] if default else None,
                label="Request template",
                on_change=select_template,
            ))
            ui.label("Floor plan request").classes("t01a-section mt-2")
            request = ui.textarea(
                "Request JSON",
                value=json.dumps(default["template_data"], indent=2) if default else "{}",
            ).classes("w-full").props(
                'outlined input-style="font-family: monospace; min-height: 360px; max-height: 55vh; overflow-y: auto"'
            )
        with ui.column().classes("lab-setup-sidebar"):
            ui.label("Search settings").classes("t01a-section")
            engine = _field(ui.select(
                {"map_elites": "MAP-Elites", "optuna": "Optuna baseline"},
                value="map_elites",
                label="Search engine",
            ))
            with ui.grid(columns=2).classes("w-full gap-3"):
                evaluations = _field(ui.number("Max evaluations", value=1000, min=1, precision=0))
                seconds = _field(ui.number("Time limit (s)", value=60, min=0.1))
            ui.label("Search stops when either limit is reached. The current evaluation may finish first.").classes("t01a-note")
            seed = _field(ui.number("Random seed", value=42, min=0, precision=0))
            with ui.expansion("Advanced settings", icon="tune").classes("w-full border rounded"):
                ui.label("Archive & mutation").classes("font-semibold text-sm")
                with ui.grid(columns=2).classes("w-full gap-3"):
                    batch = _field(ui.number("Batch size", value=16, min=1, precision=0))
                    hbins = _field(ui.number("Horizontal bins", value=3, min=1, precision=0))
                    vbins = _field(ui.number("Vertical bins", value=3, min=1, precision=0))
                    csigma = _field(ui.number("Coordinate sigma", value=1.5, min=0.001))
                    hsigma = _field(ui.number("Hallway sigma", value=1, min=0.001))
                    elites = _field(ui.number("Elite count", value=5, min=1, precision=0))
                ui.label("Optional solver evaluation").classes("font-semibold text-sm mt-2")
                with ui.grid(columns=2).classes("w-full gap-3"):
                    attempts = _field(ui.number("Solver attempts", value=0, min=0, precision=0))
                    solver_seconds = _field(ui.number("Solver budget (s)", value=60, min=0.1))
                ui.label("Zero attempts runs candidate search only.").classes("t01a-note")
                diagnostics = ui.checkbox("Detailed diagnostics")
            message = ui.label().classes("text-red-300")

            async def start():
                try:
                    from .worker import start as start_worker

                    selected_profile = next(r for r in profiles if r["id"] == profile.value)
                    selected_template = next(
                        (r for r in templates if r["id"] == template.value), None
                    )
                    settings = Settings(
                        engine=engine.value,
                        evaluations=int(evaluations.value),
                        seconds=float(seconds.value),
                        batch_size=int(batch.value),
                        seed=int(seed.value),
                        horizontal_bins=int(hbins.value),
                        vertical_bins=int(vbins.value),
                        coordinate_sigma=float(csigma.value),
                        hallway_sigma=float(hsigma.value),
                        elite_count=int(elites.value),
                        solver_attempts=int(attempts.value),
                        solver_seconds=float(solver_seconds.value),
                        diagnostics=bool(diagnostics.value),
                    )
                    payload = json.loads(request.value)
                    runtime.codec.validate_payload(selected_profile["configuration_data"])
                    from fpg_lab.inputs import FloorPlanRequest

                    FloorPlanRequest.model_validate(payload)
                    provenance = {
                        "profile_id": selected_profile["id"],
                        "profile_hash": selected_profile["config_hash"],
                        "template_id": template.value,
                        "template_name": selected_template["name"] if selected_template else None,
                    }
                    path = start_worker(
                        payload,
                        deepcopy(selected_profile["configuration_data"]),
                        settings,
                        provenance,
                    )
                    ui.navigate.to(f"/experiments/t01a/runs/{path.name}")
                except Exception as exc:
                    message.set_text(str(exc))

            button = action_button("Start search", role="main", icon="play_arrow", on_click=start).classes("w-full").props("no-caps")
            if not available or not profiles or not templates:
                button.disable()
            ui.separator()
            ui.label("Recent runs").classes("t01a-section")
            with ui.column().classes("w-full gap-0 max-h-64 overflow-y-auto"):
                found = False
                if storage.ROOT.exists():
                    for folder in sorted(
                        storage.ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
                    )[:20]:
                        if not (folder / "manifest.json").exists():
                            continue
                        try:
                            info = storage.recover(folder)
                        except (OSError, ValueError, KeyError):
                            continue
                        found = True
                        with ui.row().classes("t01a-run-row"):
                            with ui.column().classes("gap-0"):
                                ui.link(folder.name[:8], f"/experiments/t01a/runs/{folder.name}").classes("font-medium no-underline")
                                ui.label(f"{_title(info.get('settings', {}).get('engine'))} · {info.get('evaluated', 0)} evaluations").classes("t01a-note")
                            ui.label(_title(info.get("status"))).classes("text-xs lab-muted")
                if not found:
                    ui.label("No saved runs yet.").classes("t01a-note")


async def result_page(run_id):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        shell("T01A · Unknown run", back_link="/experiments/t01a")
        return
    path = storage.ROOT / run_id
    try:
        manifest = storage.recover(path)
    except (OSError, ValueError):
        shell("T01A · Run not found", back_link="/experiments/t01a")
        return
    _styles()
    workspace = ResultWorkspace(
        f"T01A · {run_id[:8]}",
        back_link="/experiments/t01a",
        views=("Live", "Archive", "Replay", "Compare", "Statistics"),
        default="Live" if manifest["status"] in ("running", "solving") else "Archive",
    )
    ui.query(".nicegui-content").classes("t01a-view")
    state = {
        "manifest": manifest,
        "selected": manifest["elites"][0]["cell"] if manifest.get("elites") else None,
        "replay": 0,
        "playing": False,
        "last_count": -1,
        "latest_current": -1,
        "replay_max": 1,
        "archive_sync": False,
        "slice_chosen": bool(manifest.get("elites")),
    }
    with workspace.controls:
        ui.label("Run overview").classes("t01a-section")
        status = ui.label().classes("text-sm font-semibold")
        stop_reason = ui.label().classes("t01a-note")
        ui.label("Candidate budget").classes("text-xs lab-muted")
        evaluation_progress = ui.linear_progress(value=0, show_value=False).classes("w-full")
        evaluation_text = ui.label().classes("text-sm tabular-nums")
        ui.label("Search time").classes("text-xs lab-muted")
        time_progress = ui.linear_progress(value=0, show_value=False, color="info").classes("w-full")
        time_text = ui.label().classes("text-sm tabular-nums")
        with ui.grid(columns=2).classes("w-full gap-2"):
            best_metric = _metric("Best score")
            coverage_metric = _metric("Coverage")
            usable_metric = _metric("Usable")
            rejected_metric = _metric("Rejected")
        stats = ui.label().classes("text-xs lab-muted whitespace-pre-line")

        def cancel():
            from .worker import cancel as cancel_worker

            if cancel_worker(path):
                cancel_button.disable()
                state["cancel_requested"] = True
                ui.notify("Cancellation requested; the current Core call may finish first")
            else:
                ui.notify("This run is no longer active")

        cancel_button = action_button("Cancel run", role="danger", on_click=cancel).props("outline no-caps").classes("w-full")
    with workspace.main("Live"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Current candidate").classes("t01a-section")
            with ui.row().classes("items-center gap-3"):
                live_mode = ui.toggle(["Refined", "Raw"], value="Refined").props("dense no-caps")
                live_routes = ui.checkbox("Show routes").props("dense")
        live_info = ui.label("Waiting for the first evaluation").classes("text-sm lab-muted")
        with ui.column().classes("t01a-panel w-full"):
            live_plot = ui.plotly(candidate_map(None)).classes("t01a-plot")
            ui.label("Room hints · front is Y = 0 · dimensions in project units").classes("t01a-note")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Best candidate score").classes("font-semibold")
                live_history = ui.plotly(_chart("Best score")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("Archive coverage").classes("font-semibold")
                live_coverage = ui.plotly(_chart("Coverage")).classes("t01a-history")
    with workspace.main("Archive"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Candidate archive").classes("t01a-section")
            archive_count = ui.label().classes("text-sm lab-muted")
        ui.label("Each occupied cell retains its highest-scoring usable candidate. Select a cell to inspect it.").classes("t01a-note")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                hallway = _field(ui.select(
                    {i: str(i) for i in range((manifest.get("dimensions") or [1, 1, 1])[2])},
                    value=manifest["elites"][0]["cell"][2] if manifest.get("elites") else 0,
                    label="Retained hallway count",
                ))
                slice_info = ui.label().classes("text-sm lab-muted")
                matrix = ui.column().classes("w-full gap-2")
                archive_plot = ui.plotly(_chart("Archive")).classes("t01a-archive-plot")
                archive_plot.set_visibility(False)
                ui.label("Empty = no elite · score / 100 · outlined cell = selected").classes("t01a-note")
            with ui.column().classes("t01a-panel"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Selected hint map").classes("font-semibold")
                    archive_mode = ui.toggle(["Refined", "Raw"], value="Refined").props("dense no-caps")
                cell_select = _field(ui.select({}, label="Inspect elite"))
                archive_map = ui.plotly(candidate_map(None)).classes("t01a-plot")
                ui.label("Room hints, not a solved floor plan.").classes("t01a-note")
    with workspace.context("Archive"):
        ui.label("Selected elite").classes("t01a-section")
        selected_context = ui.label("No elite selected").classes("text-sm whitespace-pre-line")
        archive_info = ui.column().classes("w-full gap-2")
        solve_limit = _field(ui.number("Solver time limit (s)", value=5, min=0.1))

        def download():
            try:
                from .solver import export

                selected = next(
                    e
                    for e in state["manifest"]["elites"]
                    if e["evaluation_id"] == cell_select.value
                )
                ui.download(
                    json.dumps(export(state["manifest"], selected), indent=2).encode(),
                    f"t01a-{selected['evaluation_id']}.json",
                )
            except Exception as exc:
                ui.notify(str(exc), type="negative")

        export_button = action_button("Export hint map", icon="download", on_click=download).props("outline no-caps").classes("w-full")

        def solve_selected():
            try:
                from .worker import start_solve

                start_solve(path, cell_select.value, float(solve_limit.value))
                ui.notify("Solver started")
            except Exception as exc:
                ui.notify(str(exc), type="negative")

        solve_button = action_button("Solve selected", icon="play_arrow", on_click=solve_selected).props("no-caps").classes("w-full")
    with workspace.main("Replay"):
        ui.label("Evaluation replay").classes("t01a-section")
        replay_info = ui.label("No evaluations yet").classes("text-sm whitespace-pre-line")
        replay_slider = ui.slider(min=0, max=1, value=0, step=1).classes("w-full")
        replay_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        replay_routes = ui.checkbox("Show routes")
        with ui.row():
            action_button(
                "Previous",
                on_click=lambda: replay_slider.set_value(max(0, replay_slider.value - 1)),
            )
            action_button(
                "Play / pause", on_click=lambda: state.update(playing=not state["playing"])
            )
            action_button(
                "Next",
                on_click=lambda: replay_slider.set_value(
                    min(state["replay_max"], replay_slider.value + 1)
                ),
            )
            speed = ui.select([0.5, 1, 2, 4], value=1, label="Speed")
        replay_plot = ui.plotly(candidate_map(None)).classes("t01a-plot")
    with workspace.main("Compare"):
        ui.label("Compare candidates").classes("t01a-section")
        compare_select = _field(ui.select({}, multiple=True, label="Select up to three elites"))
        compare_mode = ui.toggle(["Refined", "Raw"], value="Refined")
        compare_content = ui.row().classes("w-full items-start")
    with workspace.main("Statistics"):
        ui.label("Search statistics").classes("t01a-section")
        with ui.element("div").classes("t01a-split"):
            with ui.column().classes("t01a-panel"):
                ui.label("Candidate quality (0–100)").classes("font-semibold")
                history_plot = ui.plotly(_chart("Candidate quality")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("Archive coverage").classes("font-semibold")
                coverage_plot = ui.plotly(_chart("Coverage")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("QD score (sum of elite scores)").classes("font-semibold")
                qd_plot = ui.plotly(_chart("QD score")).classes("t01a-history")
            with ui.column().classes("t01a-panel"):
                ui.label("Evaluation stage timings").classes("font-semibold")
                timings_plot = ui.plotly(_chart("Stage timings")).classes("t01a-history")
        with ui.column().classes("t01a-panel w-full"):
            ui.label("Run results").classes("font-semibold")
            summary = ui.label().classes("whitespace-pre-line text-sm")
            comparison = _field(ui.select({}, label="Compare with saved run"))
            comparison_text = ui.label().classes("whitespace-pre-line text-sm")

    def update_plot(widget, fig):
        widget.figure = fig
        widget.update()

    def map_figure(record, mode, routes=False, title="Candidate"):
        raw = record.get("raw") or {}
        refined = record.get("refined") or {}
        candidate = raw if mode == "Raw" else refined
        fig = candidate_map(candidate, title=title)
        fig.update_layout(
            title=None, paper_bgcolor="#202020", plot_bgcolor="#191919",
            margin=dict(l=42, r=18, t=18, b=42), showlegend=False,
            uirevision=f"{title}-{mode}",
        )
        grid = candidate.get("grid") or {}
        xs, ys = grid.get("x_positions") or [], grid.get("y_positions") or []
        if xs and ys:
            pad = max(max(xs) - min(xs), max(ys) - min(ys)) * .04 or 1
            fig.update_xaxes(range=[min(xs) - pad, max(xs) + pad], constrain="domain",
                             title="X · units", showgrid=False)
            fig.update_yaxes(range=[min(ys) - pad, max(ys) + pad], constrain="domain",
                             title="Y · units", showgrid=False)
        for trace in fig.data:
            if trace.mode == "markers+text":
                trace.text = [str(trace.name).replace("attached_bathroom", "Attached bath").replace(
                    "living_room", "Living").replace("dining_room", "Dining").replace("_", " ").title()]
                trace.textfont = dict(size=11)
                trace.marker.size = 10
        if not candidate:
            fig.add_annotation(text=f"No {mode.lower()} hints recorded", x=.5, y=.5,
                               xref="paper", yref="paper", showarrow=False)
        if mode == "Refined" and raw and refined:
            kept = {(p["room_id"], p["hint_index"]) for p in refined.get("points", [])}
            removed = [
                p for p in raw.get("points", []) if (p["room_id"], p["hint_index"]) not in kept
            ]
            if removed:
                fig.add_scatter(
                    x=[p["x"] for p in removed],
                    y=[p["y"] for p in removed],
                    mode="markers",
                    name="Removed hints",
                    marker=dict(symbol="circle-open", size=14, color="#aeb9c4"),
                )
        if routes:
            result = (record.get("circulation") or {}).get("result") or {}
            for route in (result.get("final_circulation") or {}).get("routes", []):
                nodes = route.get("nodes", [])
                fig.add_scatter(
                    x=[p["x"] for p in nodes],
                    y=[p["y"] for p in nodes],
                    mode="lines",
                    name=route.get("rule_name", "Route"),
                    opacity=0.6,
                )
        return fig

    def render_archive():
        if state["archive_sync"]:
            return
        state["archive_sync"] = True
        try:
            data = state["manifest"]
            dims = data.get("dimensions") or [1, 1, 1]
            elites = data.get("elites") or []
            counts = [0] * dims[2]
            for elite in elites:
                counts[elite["cell"][2]] += 1
            archive_count.set_text(f"{len(elites)} / {data['capacity']} occupied" if data.get("capacity") else "Awaiting preprocessing")
            h = hallway.value
            if not state["slice_chosen"] and elites:
                h = elites[0]["cell"][2]
                state["slice_chosen"] = True
            if h not in range(dims[2]):
                h = 0
            slice_options = {i: f"{i} hallways · {count}/{dims[0] * dims[1]} occupied" for i, count in enumerate(counts)}
            if hallway.options != slice_options or hallway.value != h:
                hallway.set_options(slice_options, value=h)
            slice_elites = [e for e in elites if e["cell"][2] == h]
            by_cell = {(e["cell"][0], e["cell"][1]): e for e in slice_elites}
            selected = next((e for e in slice_elites if e["cell"] == state["selected"]), None)
            if selected is None and slice_elites:
                selected = max(slice_elites, key=lambda e: e["score"])
            state["selected"] = selected["cell"] if selected else None
            eid = selected["evaluation_id"] if selected else None
            options = {e["evaluation_id"]: f"{_cell_label(e['cell'])} · #{e['evaluation_id']} · {e['score']:.2f}" for e in slice_elites}
            if cell_select.options != options or cell_select.value != eid:
                cell_select.set_options(options, value=eid)
            compare_options = {e["evaluation_id"]: f"{_cell_label(e['cell'])} · #{e['evaluation_id']} · {e['score']:.2f}" for e in elites[:100]}
            if selected:
                compare_options[eid] = options[eid]
            comparison_ids = [v for v in (compare_select.value or []) if v in compare_options]
            if compare_select.options != compare_options or comparison_ids != (compare_select.value or []):
                compare_select.set_options(compare_options, value=comparison_ids)
            slice_info.set_text(f"{len(slice_elites)} of {dims[0] * dims[1]} cells occupied" if slice_elites else
                                "No elites in this slice" if data.get("capacity") else "Waiting for archive dimensions")

            def intervals(n):
                return [f"{-1 + 2 * i / n:.2f} to {-1 + 2 * (i + 1) / n:.2f}" for i in range(n)]

            applicable = data.get("relative_applicable", True)
            # Native buttons make selection and the empty-cell state explicit.
            # Keep a bounded chart fallback for unusually large configured slices.
            small = dims[0] * dims[1] <= 100 and max(dims[:2]) <= 10
            matrix.set_visibility(small)
            archive_plot.set_visibility(not small)
            matrix.clear()
            if small:
                with matrix:
                    ui.label("Private relative to public · rear ↑" if applicable else "Position not applicable").classes("t01a-note")
                    with ui.element("div").classes("t01a-matrix").style(
                        f"grid-template-columns: minmax(52px, .65fr) repeat({dims[0]}, minmax(0, 1fr))"
                    ):
                        for y in reversed(range(dims[1])):
                            label = intervals(dims[1])[y] if applicable else "N/A"
                            ui.label(label).classes("t01a-matrix-label")
                            for x in range(dims[0]):
                                item = by_cell.get((x, y))
                                if item is None:
                                    ui.button("—").props("flat no-caps").classes("t01a-cell text-grey-6").disable()
                                    continue
                                cell = ui.button(f"{item['score']:.1f}",
                                    on_click=lambda _, value=item["evaluation_id"]: cell_select.set_value(value))
                                strength = min(1.0, max(0.0, item["score"] / 100))
                                cell.props("unelevated no-caps").classes("t01a-cell")
                                cell.style(f"background: hsl(166, 45%, {18 + 28 * strength:.1f}%) !important; color: white !important")
                                cell.tooltip(f"{_cell_label(item['cell'])} · evaluation #{item['evaluation_id']} · {item['score']:.2f}")
                                if item["evaluation_id"] == eid:
                                    cell.classes("t01a-cell-selected")
                        ui.label("Front ↓").classes("t01a-matrix-label")
                        for x in range(dims[0]):
                            ui.label(intervals(dims[0])[x] if applicable else "N/A").classes("t01a-matrix-label")
                    ui.label("← Private left of public · private right of public →" if applicable else "").classes("t01a-note")
            else:
                z = [[None] * dims[0] for _ in range(dims[1])]
                for (x, y), item in by_cell.items():
                    z[y][x] = item["score"]
                fig = _chart("Archive")
                fig.add_trace(go.Heatmap(z=z, zmin=0, zmax=100, colorscale="Viridis",
                    hoverongaps=False, xgap=2, ygap=2,
                    hovertemplate="X bin %{x} · Y bin %{y}<br>Score %{z:.2f}<extra></extra>"))
                if selected:
                    fig.add_scatter(x=[selected["cell"][0]], y=[selected["cell"][1]], mode="markers",
                        marker=dict(symbol="square-open", size=16, color="white", line=dict(width=2)),
                        showlegend=False, hoverinfo="skip")
                fig.update_xaxes(title="Left → right" if applicable else "N/A", range=[-.5, dims[0] - .5],
                                 tickmode="linear", dtick=max(1, dims[0] // 8))
                fig.update_yaxes(title="Front → rear" if applicable else "N/A", range=[-.5, dims[1] - .5],
                                 tickmode="linear", dtick=max(1, dims[1] // 8))
                update_plot(archive_plot, fig)

            selected_context.set_text(
                f"{_cell_label(selected['cell'])} · Evaluation #{eid}\nScore {_score(selected['score'])} / 100"
                if selected else "No elite selected")
            archive_info.clear()
            with archive_info:
                if selected:
                    m = selected["measures"]
                    ui.label(f"Relative X: {m[0]:+.3f}  ·  Y: {m[1]:+.3f}" if applicable else "Relative position: N/A").classes("t01a-note")
                    ui.label(f"Retained hallways: {int(m[2])}").classes("t01a-note")
                    evaluators = (selected["record"].get("scoring") or {}).get("evaluator_results", [])
                    if evaluators:
                        with ui.expansion("Evaluator scores").classes("w-full"):
                            for ev in evaluators:
                                with ui.row().classes("w-full items-center justify-between gap-2"):
                                    ui.label(_title(ev["evaluator_key"])).classes("text-xs lab-muted")
                                    ui.label(_score(ev.get("raw_score"))).classes("text-xs tabular-nums")
                    attempt = next((a for a in reversed(data.get("solver", [])) if a["evaluation_id"] == eid), None)
                    if attempt:
                        result = (attempt.get("result") or {}).get("result") or {}
                        ui.label(f"Solver: {_title(result.get('status', 'error'))}").classes("text-sm")
                        if result.get("floor_plan"):
                            with ui.expansion("Solver geometry").classes("w-full"):
                                ui.plotly(floor_plan(result["floor_plan"], title="Solver result")).classes("w-full").style("height: 280px")
            export_button.set_enabled(selected is not None)
            solve_button.set_enabled(selected is not None and data["status"] not in ("running", "solving"))
            update_plot(archive_map, map_figure(selected["record"], archive_mode.value, title="Selected elite")
                        if selected else map_figure({}, archive_mode.value, title="Selected elite"))
        finally:
            state["archive_sync"] = False

    def render_replay():
        count = state["manifest"].get("evaluated", 0)
        if not count:
            replay_info.set_text("No committed evaluations yet")
            replay_slider.disable()
            return
        replay_slider.enable()
        state["replay_max"] = max(0, count - 1)
        replay_slider.props(f"max={max(1, state['replay_max'])}")
        row = next(
            islice(storage.observations(path), min(int(replay_slider.value), count - 1), None), None
        )
        if row is None:
            return
        replay_info.set_text(
            f"Evaluation #{row['evaluation_id']} of {count} · Score {_score(row.get('score'))} · Archive: {_title(row.get('archive_event', 'none'))}\n"
            + (str((row.get("error") or {}).get("message", "")) if row.get("error") else "")
        )
        update_plot(
            replay_plot,
            map_figure(row, replay_mode.value, replay_routes.value, title="Replay"),
        )

    def render_compare():
        compare_content.clear()
        with compare_content:
            if not compare_select.value:
                ui.label("Select candidates above to compare their hint maps and evaluator scores.").classes("t01a-note")
            for eid in (compare_select.value or [])[:3]:
                elite = next(
                    (e for e in state["manifest"].get("elites", []) if e["evaluation_id"] == eid),
                    None,
                )
                if elite:
                    with ui.column().classes("t01a-panel grow min-w-64").style("flex: 1 1 260px"):
                        ui.label(f"Evaluation #{eid} · {_score(elite['score'])} / 100").classes("font-semibold")
                        ui.label(_cell_label(elite["cell"])).classes("t01a-note")
                        ui.plotly(
                            map_figure(elite["record"], compare_mode.value, title=f"Elite {eid}")
                        ).classes("w-full").style("height: 360px; min-height: 360px")

                        def export_comparison(selected=elite):
                            try:
                                from .solver import export

                                document = export(state["manifest"], selected)
                                ui.download(
                                    json.dumps(document, indent=2).encode(),
                                    f"t01a-{selected['evaluation_id']}.json",
                                )
                            except Exception as exc:
                                ui.notify(str(exc), type="negative")

                        def solve_comparison(selected=elite):
                            try:
                                from .worker import start_solve

                                start_solve(
                                    path, selected["evaluation_id"], float(solve_limit.value)
                                )
                                ui.notify("Solver started")
                            except Exception as exc:
                                ui.notify(str(exc), type="negative")

                        with ui.row():
                            action_button("Export", on_click=export_comparison)
                            action_button("Solve", on_click=solve_comparison)
                        for ev in (elite["record"].get("scoring") or {}).get(
                            "evaluator_results", []
                        ):
                            ui.label(f"{_title(ev['evaluator_key'])}: {_score(ev.get('raw_score'))}").classes("text-sm lab-muted")
                        attempt = next(
                            (
                                v
                                for v in reversed(state["manifest"].get("solver", []))
                                if v["evaluation_id"] == eid
                            ),
                            None,
                        )
                        if attempt:
                            result = (attempt.get("result") or {}).get("result") or {}
                            ui.label(f"Solver: {result.get('status', 'error')}")
                            if result.get("floor_plan"):
                                ui.plotly(
                                    floor_plan(result["floor_plan"], title=f"Solver {eid}")
                                ).classes("w-full")

    def clicked(event):
        points = event.args.get("points", [])
        if points:
            point = points[0]
            elite = next(
                (
                    e
                    for e in state["manifest"].get("elites", [])
                    if e["cell"] == [int(point["x"]), int(point["y"]), int(hallway.value)]
                ),
                None,
            )
            if elite:
                cell_select.set_value(elite["evaluation_id"])

    archive_plot.on("plotly_click", clicked)
    def select_slice(_):
        if not state["archive_sync"]:
            state["slice_chosen"] = True
            state["selected"] = None
            render_archive()

    hallway.on_value_change(select_slice)
    archive_mode.on_value_change(lambda _: render_archive())

    def select_elite(event):
        if state["archive_sync"]:
            return
        elite = next(
            (e for e in state["manifest"].get("elites", []) if e["evaluation_id"] == event.value),
            None,
        )
        state["selected"] = elite["cell"] if elite else None
        render_archive()

    cell_select.on_value_change(select_elite)

    def select_compare(event):
        if state["archive_sync"]:
            return
        if len(event.value or []) > 3:
            compare_select.set_value(event.value[:3])
            ui.notify("Select at most three elites")
        render_compare()

    compare_select.on_value_change(select_compare)
    replay_slider.on_value_change(lambda _: render_replay())
    replay_mode.on_value_change(lambda _: render_replay())
    replay_routes.on_value_change(lambda _: render_replay())
    compare_mode.on_value_change(lambda _: render_compare())

    def compare_runs(_=None):
        if not comparison.value:
            comparison_text.set_text("")
            return
        try:
            other = storage.read(storage.ROOT / comparison.value)
            current = state["manifest"]
            same = (
                current.get("request") == other.get("request")
                and current.get("profile_hash") == other.get("profile_hash")
                and current.get("dimensions") == other.get("dimensions")
                and current.get("groups") == other.get("groups")
                and current["settings"]["seed"] == other["settings"]["seed"]
            )
            keys = (
                "evaluated",
                "usable",
                "elapsed",
                "best_score",
                "coverage",
                "solver_elapsed",
                "time_to_first_feasible",
            )
            comparison_text.set_text(
                (
                    "Comparable inputs and descriptors"
                    if same
                    else "Inputs, seed or descriptors differ; coverage is not comparable"
                )
                + "\nCurrent: "
                + str({k: current.get(k) for k in keys if same or k != "coverage"})
                + "\nSelected: "
                + str({k: other.get(k) for k in keys if same or k != "coverage"})
                + "\nConfigured budgets (evaluations, search seconds, solver attempts, solver seconds): "
                + str(
                    tuple(
                        current["settings"].get(k)
                        for k in ("evaluations", "seconds", "solver_attempts", "solver_seconds")
                    )
                )
                + " / "
                + str(
                    tuple(
                        other["settings"].get(k)
                        for k in ("evaluations", "seconds", "solver_attempts", "solver_seconds")
                    )
                )
            )
        except (OSError, ValueError, KeyError) as exc:
            comparison_text.set_text(str(exc))

    comparison.on_value_change(compare_runs)
    if storage.ROOT.exists():
        choices = {}
        for folder in sorted(storage.ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[
            :100
        ]:
            if folder.name != run_id and (folder / "manifest.json").exists():
                try:
                    other = storage.read(folder)
                    choices[folder.name] = (
                        f"{folder.name[:8]} / {other.get('settings', {}).get('engine', '?')} / {other.get('status', '?')}"
                    )
                except (OSError, ValueError):
                    pass
        comparison.set_options(choices)

    def refresh():
        current = None
        try:
            current_path = path / "current.json"
            if current_path.exists():
                current = storage.read(path, name="current")
                if current["evaluated"] != state["latest_current"]:
                    state["latest_current"] = current["evaluated"]
                    row = current["record"]
                    live_info.set_text(
                        f"Evaluation #{row['evaluation_id']} · Score {_score(row.get('score'))} · " + ("Usable" if row.get("usable") else "Not usable")
                    )
                    update_plot(
                        live_plot,
                        map_figure(
                            row, live_mode.value, live_routes.value, title="Current candidate"
                        ),
                    )
        except (OSError, ValueError, KeyError):
            pass
        try:
            data = storage.read(path)
        except (OSError, ValueError):
            return
        state["manifest"] = data
        active = data["status"] in ("running", "solving")
        status.set_text(_title(data["status"]))
        status.classes(remove="text-green-300 text-red-300 text-blue-300 text-orange-300")
        status.classes(add={"completed": "text-green-300", "failed": "text-red-300",
                            "running": "text-blue-300", "solving": "text-blue-300",
                            "cancelled": "text-orange-300", "interrupted": "text-orange-300"}.get(data["status"], "lab-muted"))
        stop_reason.set_text(_title(data.get("stop_reason")) or
                             ("Preparing inputs and search" if not data.get("capacity") else ""))
        cancel_button.set_visibility(active)
        if not active:
            state["cancel_requested"] = False
        cancel_button.set_enabled(active and not state.get("cancel_requested", False))
        live = (
            current
            if data["status"] == "running" and current and current["evaluated"] >= data["evaluated"]
            else data
        )
        elapsed = live.get("elapsed", 0)
        throughput = live["evaluated"] / elapsed if elapsed else 0
        evaluation_budget = data["settings"]["evaluations"]
        seconds_budget = data["settings"]["seconds"]
        evaluation_progress.set_value(min(1, live["evaluated"] / evaluation_budget))
        time_progress.set_value(min(1, elapsed / seconds_budget))
        evaluation_text.set_text(f"{live['evaluated']:,} / {evaluation_budget:,}")
        time_text.set_text(f"{elapsed:.1f} / {seconds_budget:g} s")
        best_metric.set_text(_score(data.get("best_score")))
        coverage_metric.set_text(f"{data['coverage']:.1%}" if data.get("capacity") and data.get("coverage") is not None else "—")
        usable_metric.set_text(str(live["usable"]))
        rejected_metric.set_text(str(live["rejected"]))
        stats.set_text(
            f"{_title(data['settings']['engine'])} · seed {data['settings']['seed']}\n"
            f"{throughput:.1f} evaluations/s · {_title(live.get('stage', data['status']))}\n"
            f"Archive: {len(data.get('elites', []))} / {data.get('capacity', '—')} cells (committed batches)"
        )
        update_key = (data["evaluated"], data["status"], len(data.get("solver", [])), data.get("capacity"))
        if update_key == state["last_count"]:
            return
        state["last_count"] = update_key
        if current and data["status"] == "running" and current["evaluated"] >= data["evaluated"]:
            row = current["record"]
        else:
            last = deque(storage.observations(path), maxlen=1)
            row = last[0] if last else None
        if row:
            event = next(
                (
                    e["event"]
                    for e in data.get("last_archive_events", [])
                    if e["evaluation_id"] == row["evaluation_id"]
                ),
                row.get("archive_event", "none"),
            )
            live_info.set_text(
                f"Evaluation #{row['evaluation_id']} · Score {_score(row.get('score'))} · Archive: {_title(event)}"
            )
            update_plot(
                live_plot,
                map_figure(row, live_mode.value, live_routes.value, title="Current candidate"),
            )
        render_archive()
        render_replay()
        render_compare()
        history = data.get("history", [])
        update_plot(history_plot, _history_chart(history, ("best_score", "mean_score"), score=True))
        update_plot(coverage_plot, _history_chart(history, ("coverage",), coverage=True))
        update_plot(qd_plot, _history_chart(history, ("qd_score",)))
        update_plot(live_history, _history_chart(history, ("best_score",), score=True))
        update_plot(live_coverage, _history_chart(history, ("coverage",), coverage=True))
        timings = sorted((data.get("stage_timings") or {}).items(), key=lambda item: item[1])
        timing_fig = _chart("Stage timings")
        timing_fig.add_bar(x=[v for _, v in timings], y=[_title(k) for k, _ in timings],
                           orientation="h", marker_color="#75beff",
                           hovertemplate="%{y}: %{x:.2f} s<extra></extra>")
        timing_fig.update_xaxes(title="Total seconds")
        timing_fig.update_layout(margin=dict(l=100))
        update_plot(timings_plot, timing_fig)
        compare_runs()
        attempts = data.get("solver", [])
        feasible = sum(
            (a.get("result") or {}).get("result", {}).get("status") in ("feasible", "optimal")
            for a in attempts
        )
        summary.set_text(
            f"Evaluated: {data['evaluated']:,}   ·   Usable: {data['usable']:,}   ·   Rejected: {data['rejected']:,}\n"
            f"Failed: {data.get('failed', 0)}   ·   Interrupted: {data.get('interrupted', 0)}   ·   Skipped: {data.get('skipped', 0)}\n"
            f"QD score: {_score(data.get('qd_score'))}   ·   Solver: {feasible} / {len(attempts)} feasible"
            + (f"\nLast error: {data['error']}" if data.get("error") else "")
        )
        if data["status"] not in ("running", "solving") and workspace.active_view == "Live" and not state.get("completion_notified"):
            state["completion_notified"] = True
            ui.notify("Search finished. Open Archive to inspect retained candidates.")

    def toggle_live(_):
        state["last_count"] = -1
        refresh()

    def redraw_live(_):
        state["latest_current"] = -1
        toggle_live(_)

    live_mode.on_value_change(redraw_live)
    live_routes.on_value_change(redraw_live)

    def advance():
        if state["playing"]:
            if replay_slider.value >= state["replay_max"]:
                state["playing"] = False
            else:
                replay_slider.set_value(min(state["replay_max"], replay_slider.value + 1))

    tick = {"elapsed": 0.0}

    def playback():
        if state["playing"]:
            tick["elapsed"] += 0.25 * speed.value
            if tick["elapsed"] >= 1:
                tick["elapsed"] -= 1
                advance()

    ui.timer(0.25, playback)
    ui.timer(1.0, refresh)
    refresh()
