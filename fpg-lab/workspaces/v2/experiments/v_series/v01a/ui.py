"""Saved-result selection and browser viewer integration for V-01-A."""

import json
from pathlib import Path

from infrastructure.visualization.floor_plan import floor_plan_payload
from nicegui import run, ui

from experiments.p_series.p03a.export import export_stage
from experiments.p_series.p03a.openings import OPENING_STAGE
from experiments.p_series.p03a.storage import Store
from fpg_lab.ui.components import action_button
from fpg_lab.ui.result_layout import ResultWorkspace


from .walls import wall_payload
from .labels import label_regions
from .traffic import traffic_payload


def _case_payload(record, case):
    """Adapt the last persisted stage plan, retaining openings when present."""
    stage = next((
        stage for stage in reversed(case.get("stages") or [])
        if ((stage.get("data") or {}).get("result") or {}).get("floor_plan")
        and not (stage.get("name") == OPENING_STAGE
                 and case.get("scoring_basis") == "geometry")
    ), None)
    if stage is None:
        return None
    name = str(case.get("name") or "Case")
    document = export_stage(record, case, stage)
    payload = floor_plan_payload(
        document["floor_plan"], document, name, "Saved P-03-A floor plan",
    )
    payload.update(wall_payload(document["floor_plan"], document["project_units_per_meter"]))
    room_types = {room["id"]: room["room_type"] for room in document["floor_plan"]["rooms"]}
    for room in payload.get("rooms", []):
        if room_types[room["id"]] != "hallway":
            room["label_layout"] = label_regions(room["ring"], payload["units"])
    return payload


def _register_assets(app):
    assets = Path(__file__).parent / "assets"
    three = assets / "node_modules" / "three" / "build" / "three.module.js"
    three_core = assets / "node_modules" / "three" / "build" / "three.core.js"
    controls = (assets / "node_modules" / "three" / "examples" / "jsm" / "controls"
                / "OrbitControls.js")
    viewer = Path(__file__).with_name("viewer.js")

    three_url = app.add_static_file(
        local_file=three, url_path="/v01a-assets/three.module.js",
    )
    app.add_static_file(
        local_file=three_core, url_path="/v01a-assets/three.core.js",
    )
    lines = assets / "node_modules" / "three" / "examples" / "jsm" / "lines"
    for module in ("Line2.js", "LineGeometry.js", "LineMaterial.js",
                   "LineSegments2.js", "LineSegmentsGeometry.js"):
        app.add_static_file(local_file=lines / module,
                            url_path=f"/v01a-assets/lines/{module}")
    controls_url = app.add_static_file(
        local_file=controls, url_path="/v01a-assets/OrbitControls.js",
    )
    viewer_url = app.add_static_file(
        local_file=viewer, url_path="/v01a-assets/viewer.js", max_cache_age=0,
    )

    # OrbitControls imports the bare `three` specifier. A NiceGUI import-map
    # override resolves it to the exact locally served Three.js module.
    from nicegui.dependencies import register_importmap_override

    register_importmap_override("three", three_url)
    return viewer_url, controls_url


def register_pages(*, standalone=False):
    from nicegui import app

    viewer_url, controls_url = _register_assets(app)

    @ui.page("/experiments/v01a")
    async def playground():
        store = Store()
        workspace = ResultWorkspace(
            "3D Floor Plan Visualization Playground",
            back_link="/",
            back_label="Back to experiments",
            views=("3D View",),
            with_shell=True,
        )

        ui.add_css("""
            .lab-result-sidebar:has(.v01a-fixed-controls) {
                gap: 8px; overflow: hidden;
            }
            .v01a-fixed-controls { flex: 0 0 auto; gap: 6px; }
            .v01a-visualization-context {
                flex: 1 1 0; min-height: 0; gap: 4px; overflow: hidden;
            }
            .v01a-visualization-context > .q-tabs { flex: 0 0 auto; }
            .v01a-tab-panels {
                width: 100%; flex: 1 1 0; min-height: 0;
                overflow-y: auto; background: transparent;
            }
            @media (max-height: 650px) {
                .lab-result-sidebar:has(.v01a-fixed-controls) { overflow-y: auto; }
                .v01a-visualization-context { flex: 1 0 100px; }
            }
            .v01a-layout { width: 100%; height: 100%; min-height: 0; }
            .v01a-viewport {
                position: relative; width: 100%; min-width: 0; min-height: 520px;
                flex: 1 1 auto; overflow: hidden; background: #1b1d22;
                border: 1px solid #414a57; border-radius: 5px;
            }
            .v01a-viewport canvas { display: block; width: 100%; height: 100%; }
            .v01a-status {
                position: absolute; top: 10px; left: 10px; z-index: 1;
                max-width: calc(100% - 20px); padding: 5px 8px;
                color: #c7d1df; background: #191b20dd; border-radius: 4px;
                pointer-events: none;
            }
            @media (max-width: 850px) {
                .v01a-viewport { min-height: 420px; }
            }
        """)

        with workspace.toolbar:
            with ui.row().classes("items-center gap-x-3 gap-y-1 flex-wrap"):
                toggles = {
                    key: ui.checkbox(label, value=True).props("dense").classes("text-sm")
                    for key, label in (
                        ("walls", "Walls"), ("colors", "Room colors"),
                        ("grid", "Grid"), ("edges", "Outlines"),
                        ("foundation", "Foundation"), ("labels", "Room labels"),
                    )
                }

        with workspace.main("3D View").classes("v01a-layout"):
            with ui.element("div").classes("v01a-viewport") as viewport:
                payload_status = ui.label("Starting viewer…").classes("v01a-status")
        with workspace.controls.classes("v01a-fixed-controls"):
            ui.label("Saved P-03-A result").classes("text-sm font-semibold")
            run_picker = ui.select({}, label="Run").props(
                "outlined dense clearable options-dense"
            ).classes("w-full")
            case_picker = ui.select({}, label="Case").props(
                "outlined dense clearable options-dense"
            ).classes("w-full")
            ui.separator()
            ui.label("Camera").classes("text-sm font-semibold")
            camera_picker = ui.radio(
                {"orthographic": "Orthographic", "perspective": "Perspective"},
                value="orthographic",
            ).props("dense inline").classes("w-full")
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                view_picker = ui.select(
                    {key: key.title() for key in ("isometric", "top", "front", "rear", "left", "right")},
                    value="isometric", label="View preset",
                ).props("outlined dense").classes("flex-1 min-w-0")
                reset_button = action_button("Reset", role="subtle", icon="refresh").props(
                    "dense no-caps"
                ).tooltip("Reset camera")
            height_label = ui.label("Wall height: 1.0 m").classes("text-sm")
            height_slider = ui.slider(min=0, max=2.8, step=0.1, value=1.0).props("label").classes("w-full")
            result_status = ui.label("Loading saved runs…").classes(
                "text-xs whitespace-pre-wrap lab-muted"
            )

        with workspace.context("3D View").classes("v01a-visualization-context"):
            with ui.tabs().props("dense align=left no-caps").classes("w-full") as tabs:
                evaluation_tab = ui.tab("Evaluation")
                traffic_tab = ui.tab("Traffic")
            with ui.tab_panels(tabs, value=evaluation_tab).classes("v01a-tab-panels"):
                with ui.tab_panel(evaluation_tab).classes("p-0"):
                    ui.label("No evaluation overlays available yet.").classes("text-sm lab-muted")
                with ui.tab_panel(traffic_tab).classes("p-0"):
                    traffic_message = ui.label("Select a saved case.").classes("text-xs lab-muted")
                    show_paths = ui.checkbox("Show walking paths", value=False).props("dense").classes("text-sm")
                    show_heatmap = ui.checkbox("Show traffic heatmap", value=False).props("dense").classes("text-sm")
                    with ui.column().classes("w-full gap-1") as heatmap_controls:
                        ui.label("Heatmap opacity").classes("text-xs")
                        heatmap_opacity = ui.slider(min=10, max=100, step=1, value=85).props("label").classes("w-full")
                        ui.label("Heat spread (m)").classes("text-xs")
                        heatmap_spread = ui.slider(min=0.1, max=0.8, step=0.1, value=0.3).props("label").classes("w-full")
                        with ui.column().classes("w-full gap-0") as heatmap_legend:
                            ui.element("div").classes("w-full rounded").style(
                                "height: 7px; background: linear-gradient(90deg, #3478B8, #35B5C4, #55C69A, #EFC34E, #D94B39)"
                            )
                            ui.label("Low traffic · High traffic").classes(
                                "w-full text-xs lab-muted text-center"
                            )
                    heatmap_controls.set_visibility(False)
                    route_picker = ui.select({"all": "All routes"}, value="all", label="Route").props(
                        "outlined dense options-dense"
                    ).classes("w-full")
                    color_picker = ui.select(
                        {"route": "Individual route", "score": "Evaluation score"},
                        value="route", label="Color by",
                    ).props("outlined dense options-dense").classes("w-full")
                    mute_rooms = ui.checkbox("Mute room colors", value=True).props("dense").classes("text-sm")
                    highlight_route = ui.checkbox("Highlight selected route", value=False).props("dense").classes("text-sm")
                    route_detail = ui.label().classes("text-xs lab-muted whitespace-pre-wrap")
                    with ui.column().classes("w-full gap-0") as score_legend:
                        ui.element("div").classes("w-full rounded").style(
                            "height: 5px; background: linear-gradient(90deg, #e45b5b, #e7bc4b, #55bd80)"
                        )
                        ui.label("0 poor · 50 fair · 100 strong").classes(
                            "w-full text-xs lab-muted text-center"
                        )
                    score_legend.set_visibility(False)
                    show_paths.set_enabled(False)
                    show_heatmap.set_enabled(False)
                    heatmap_opacity.set_enabled(False)
                    heatmap_spread.set_enabled(False)
                    route_picker.set_enabled(False)
                    color_picker.set_enabled(False)
                    mute_rooms.set_enabled(False)
                    highlight_route.set_enabled(False)

        client = ui.context.client
        await client.connected()
        try:
            await ui.run_javascript(
                f"import({json.dumps(viewer_url)}).then(module => "
                f"module.mount(getHtmlElement({viewport.id}),"
                f"{json.dumps(controls_url)},'orthographic'))",
                timeout=15.0,
            )
        except Exception as exc:
            result_status.set_text(f"3D viewer failed to initialize: {exc}")
            payload_status.set_text("Viewer unavailable")
            return

        record = None
        load_generation = 0
        current_traffic = {"available": False, "routes": []}

        def update_traffic_controls(data):
            nonlocal current_traffic
            current_traffic = data
            available = data.get("available", False)
            traffic_message.set_text(data.get("message", ""))
            traffic_message.set_visibility(not available)
            if not available:
                show_paths.value = False
            options = {"all": "All routes"}
            options.update({str(i): route["name"] for i, route in enumerate(data.get("routes", []))})
            route_picker.options = options
            route_picker.value = "all"
            route_picker.set_enabled(available)
            route_picker.update()
            show_paths.set_enabled(available)
            show_heatmap.set_enabled(available)
            if not available:
                show_heatmap.value = False
            heatmap_controls.set_visibility(available and show_heatmap.value)
            heatmap_opacity.set_enabled(available and show_heatmap.value)
            heatmap_spread.set_enabled(available and show_heatmap.value)
            color_picker.set_enabled(available)
            mute_rooms.set_enabled(available and (show_paths.value or show_heatmap.value))
            highlight_route.set_enabled(False)
            route_detail.set_text("")
            score_legend.set_visibility(available and color_picker.value == "score")

        def update_route_detail():
            selected = route_picker.value
            routes = current_traffic.get("routes", [])
            route = (routes[int(selected)] if selected is not None and str(selected).isdigit()
                     and int(selected) < len(routes) else None)
            active = current_traffic.get("available", False) and (show_paths.value or show_heatmap.value)
            mute_rooms.set_enabled(active)
            heatmap_controls.set_visibility(current_traffic.get("available", False) and show_heatmap.value)
            heatmap_opacity.set_enabled(current_traffic.get("available", False) and show_heatmap.value)
            heatmap_spread.set_enabled(current_traffic.get("available", False) and show_heatmap.value)
            highlight_route.set_enabled(active and route is not None)
            if not route:
                route_detail.set_text("")
            else:
                distance = route.get("distance")
                score = route.get("score")
                detail = []
                if isinstance(distance, (int, float)):
                    detail.append(
                        f"Walking distance: {distance / current_traffic.get('units', 10):.2f} m"
                    )
                if isinstance(score, (int, float)):
                    detail.append(f"Evaluation score: {score:.1f} / 100")
                route_detail.set_text(" · ".join(detail) or "No distance or score was saved.")
            score_legend.set_visibility(color_picker.value == "score" and current_traffic.get("available", False))

        async def change_traffic(_event=None):
            update_route_detail()
            await viewer_control("setTraffic", {
                "visible": show_paths.value,
                "heatmap": show_heatmap.value,
                "opacity": heatmap_opacity.value / 100,
                "spread": heatmap_spread.value,
                "route": route_picker.value,
                "colorBy": color_picker.value,
                "muteRooms": mute_rooms.value,
                "highlight": highlight_route.value,
            })

        async def update_viewer(payload):
            try:
                result = await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.update(getHtmlElement({viewport.id}),"
                    f"{json.dumps(payload, allow_nan=False)}))"
                )
            except (TypeError, ValueError, RuntimeError) as exc:
                result_status.set_text(f"Could not send the floor-plan payload: {exc}")
                return False
            if isinstance(result, dict):
                payload_status.set_text(
                    f"Payload received · {result.get('rooms', 0)} rooms · "
                    f"{result.get('walls', 0)} walls · {result.get('openings', 0)} openings"
                )
            return True

        async def render_case():
            if record is None or case_picker.value is None:
                result_status.set_text("Select a saved run and case.")
                update_traffic_controls({"available": False, "message": "Select a saved case.", "routes": []})
                await update_viewer(None)
                return

            cases = record.get("cases") or []
            index = case_picker.value
            if not isinstance(index, int) or not 0 <= index < len(cases):
                result_status.set_text("The selected case is unavailable.")
                update_traffic_controls({"available": False, "message": "Selected case is unavailable.", "routes": []})
                await update_viewer(None)
                return
            case = cases[index]
            name = str(case.get("name") or f"Case {index + 1}")
            try:
                payload = _case_payload(record, case)
                if payload is None:
                    result_status.set_text(
                        f"{name} has no final floor plan (status: {case.get('status', 'unknown')})."
                    )
                    update_traffic_controls({"available": False,
                                              "message": "No floor plan is available for this case.",
                                              "routes": []})
                    await update_viewer(None)
                    return
                traffic = traffic_payload(case, payload.get("rooms", []), payload)
                traffic["units"] = payload.get("units", 10)
                payload["traffic"] = traffic
                update_traffic_controls(traffic)
                sent = await update_viewer(payload)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                result_status.set_text(f"Saved floor-plan data is invalid: {exc}")
                update_traffic_controls({"available": False,
                                         "message": "Saved case data is invalid.", "routes": []})
                await update_viewer(None)
                return
            if not sent:
                return
            await change_traffic()
            result_status.set_text(
                f"Run #{run_picker.value} · {name} · {case.get('status', 'unknown')}"
            )

        async def load_run(run_id):
            nonlocal record, load_generation
            load_generation += 1
            generation = load_generation
            if run_id is None:
                record = None
                case_picker.options = {}
                case_picker.value = None
                case_picker.update()
                result_status.set_text("Select a saved run and case.")
                await update_viewer(None)
                return
            try:
                loaded = await run.io_bound(store.read_run, int(run_id))
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                if generation == load_generation:
                    record = None
                    case_picker.options = {}
                    case_picker.value = None
                    case_picker.update()
                    result_status.set_text(f"Could not load run #{run_id}: {exc}")
                    update_traffic_controls({"available": False, "message": "Run could not be loaded.", "routes": []})
                    await update_viewer(None)
                return
            if generation != load_generation:
                return
            cases = (loaded.get("cases") or []) if isinstance(loaded, dict) else None
            if not isinstance(loaded, dict) or not isinstance(cases, list) or any(
                not isinstance(case, dict) for case in cases
            ):
                record = None
                case_picker.options = {}
                case_picker.value = None
                case_picker.update()
                result_status.set_text(f"Run #{run_id} contains invalid saved case data.")
                update_traffic_controls({"available": False, "message": "Saved case data is invalid.", "routes": []})
                await update_viewer(None)
                return
            loaded["cases"] = cases
            record = loaded
            case_picker.options = {
                index: f"{case.get('name') or f'Case {index + 1}'} · "
                f"{case.get('status', 'unknown')}"
                for index, case in enumerate(cases)
            }
            case_picker.value = next(iter(case_picker.options), None)
            case_picker.update()
            if not cases:
                result_status.set_text("This run has no saved cases.")
                update_traffic_controls({"available": False, "message": "This run has no saved cases.", "routes": []})
                await update_viewer(None)
            else:
                await render_case()

        async def change_run(event):
            await load_run(event.value)

        async def change_case(_event):
            await render_case()

        async def change_camera(event):
            try:
                await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.setProjection(getHtmlElement({viewport.id}),"
                    f"{json.dumps(event.value)}))"
                )
            except (RuntimeError, ValueError) as exc:
                result_status.set_text(f"Could not change camera: {exc}")

        async def reset_camera():
            try:
                await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.reset(getHtmlElement({viewport.id})))"
                )
            except (RuntimeError, ValueError) as exc:
                result_status.set_text(f"Could not reset camera: {exc}")

        async def viewer_control(method, *args):
            arguments = ",".join(json.dumps(arg) for arg in args)
            await ui.run_javascript(
                f"import({json.dumps(viewer_url)}).then(module => "
                f"module.{method}(getHtmlElement({viewport.id}),{arguments}))"
            )

        async def change_height(event):
            height_label.set_text(f"Wall height: {event.value:.1f} m")
            await viewer_control("setSetting", "wallHeight", event.value)

        async def change_view(event):
            await viewer_control("setView", event.value)

        def bind_toggle(key, control):
            async def change(event):
                await viewer_control("setSetting", key, event.value)
            control.on_value_change(change)

        height_slider.on_value_change(change_height)
        view_picker.on_value_change(change_view)
        for key, control in toggles.items():
            bind_toggle(key, control)

        show_paths.on_value_change(change_traffic)
        show_heatmap.on_value_change(change_traffic)
        heatmap_opacity.on_value_change(change_traffic)
        heatmap_spread.on_value_change(change_traffic)
        route_picker.on_value_change(change_traffic)
        color_picker.on_value_change(change_traffic)
        mute_rooms.on_value_change(change_traffic)
        highlight_route.on_value_change(change_traffic)

        run_picker.on_value_change(change_run)
        case_picker.on_value_change(change_case)
        camera_picker.on_value_change(change_camera)
        reset_button.on_click(reset_camera)

        try:
            history = await run.io_bound(store.history, 50)
        except (OSError, RuntimeError, ValueError) as exc:
            result_status.set_text(f"Could not list saved runs: {exc}")
            payload_status.set_text("No payload loaded")
            return
        run_picker.options = {
            run_id: f"Run #{run_id} · {status}" for run_id, status in history
        }
        run_picker.value = next(iter(run_picker.options), None)
        run_picker.update()
        if run_picker.value is None:
            result_status.set_text("No saved P-03-A runs are available.")
            payload_status.set_text("No payload loaded")
        else:
            await load_run(run_picker.value)
