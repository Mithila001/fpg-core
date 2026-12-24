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


def _stage_payload(record, case, stage):
    """Adapt one saved stage plan with the normal V-01-A geometry helpers."""
    name = str(case.get("name") or "Case")
    document = export_stage(record, case, stage)
    payload = floor_plan_payload(
        document["floor_plan"], document, name, "Saved P-03-A floor plan",
    )
    payload.update(wall_payload(document["floor_plan"], document["project_units_per_meter"]))
    payload["identity_redirects"] = document["floor_plan"].get("identity_redirects", {})
    room_types = {room["id"]: room["room_type"] for room in document["floor_plan"]["rooms"]}
    for room in payload.get("rooms", []):
        if room_types[room["id"]] != "hallway":
            room["label_layout"] = label_regions(room["ring"], payload["units"])
    return payload


def _replay_frames(record, case):
    """Prepare successful saved stage frames in their recorded order."""
    success_statuses = {"feasible", "optimal", "success"}
    frames = []
    for stage in case.get("stages") or []:
        result = ((stage.get("data") or {}).get("result") or {})
        plan = result.get("floor_plan")
        status = result.get("status")
        if (not isinstance(plan, dict) or not plan
                or (status and status not in success_statuses)
                or (stage.get("name") == OPENING_STAGE
                    and case.get("scoring_basis") == "geometry")):
            continue

        if stage.get("name") == "Post-process":
            details = (stage.get("data") or {}).get("details") or {}
            for execution in details.get("executions") or []:
                snapshot = execution.get("floor_plan_snapshot")
                if execution.get("status") != "changed" or not isinstance(snapshot, dict):
                    continue
                processor_id = str(execution.get("processor_id") or "Processor")
                processor_name = processor_id.replace("_", " ").title()
                processor_stage = {
                    "name": "Post-process",
                    "data": {"result": {"status": "success", "floor_plan": snapshot}},
                }
                try:
                    payload = _stage_payload(record, case, processor_stage)
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
                frames.append({
                    "kind": "processor", "name": processor_name,
                    "payload": payload, "traffic_eligible": False,
                })
        try:
            payload = _stage_payload(record, case, stage)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        frames.append({
            "kind": "stage", "name": str(stage.get("name") or "Stage"),
            "payload": payload, "traffic_eligible": False,
        })

    unique = []
    for frame in frames:
        payload = frame["payload"]
        geometry = {
            "boundary": payload.get("boundary"),
            "rooms": sorted(payload.get("rooms", []), key=lambda room: str(room["id"])),
            "openings": sorted(payload.get("openings", []), key=lambda opening: str(opening["id"])),
            "identity_redirects": payload.get("identity_redirects", {}),
            "wall_footprints": payload.get("wall_footprints"),
        }
        same = bool(unique and unique[-1]["_geometry"] == geometry)
        if same and frame["kind"] == "processor":
            continue
        if (same and frame["name"] == "Post-process"
                and unique[-1]["kind"] == "processor"):
            # Keep the processor label while retaining the authoritative final payload.
            frame = {**frame, "name": unique[-1]["name"] + " · Post-process complete",
                     "stage_name": "Post-process"}
            unique[-1] = {**frame, "_geometry": geometry}
        else:
            unique.append({**frame, "_geometry": geometry})
    for frame in unique:
        frame.pop("_geometry")
    return unique


def _case_payload(record, case):
    """Adapt the last successful saved stage, retaining openings when present."""
    frames = _replay_frames(record, case)
    return frames[-1]["payload"] if frames else None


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
                replay_tab = ui.tab("Replay")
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
                with ui.tab_panel(replay_tab).classes("p-0"):
                    replay_stage_name = ui.label("Select a saved case.").classes(
                        "text-sm font-semibold"
                    )
                    replay_stage_position = ui.label("No usable stages").classes("text-xs lab-muted")
                    animate_replay = ui.checkbox(
                        "Animate transitions", value=True,
                    ).props("dense").classes("text-sm")
                    replay_timeline = ui.slider(
                        min=0, max=1, step=1, value=0,
                    ).props("label").classes("w-full")
                    replay_timeline.set_enabled(False)
                    with ui.row().classes("w-full items-center justify-center gap-1 flex-wrap"):
                        replay_first = action_button("First", role="subtle", icon="first_page").props(
                            "dense no-caps"
                        ).tooltip("First stage")
                        replay_previous = action_button("Previous", role="subtle", icon="skip_previous").props(
                            "dense no-caps"
                        ).tooltip("Previous stage")
                        replay_play = action_button("Play", role="subtle", icon="play_arrow").props(
                            "dense no-caps"
                        )
                        replay_pause = action_button("Pause", role="subtle", icon="pause").props(
                            "dense no-caps"
                        )
                        replay_next = action_button("Next", role="subtle", icon="skip_next").props(
                            "dense no-caps"
                        ).tooltip("Next stage")
                        replay_last = action_button("Last", role="subtle", icon="last_page").props(
                            "dense no-caps"
                        ).tooltip("Last stage")
                    replay_interval_label = ui.label("Playback interval: 1.5 s").classes("text-xs")
                    replay_interval = ui.slider(
                        min=0.5, max=5, step=0.5, value=1.5,
                    ).props("label").classes("w-full")
                    replay_interval.set_enabled(False)
                    replay_play.set_enabled(False)
                    replay_pause.set_enabled(False)
                    replay_first.set_enabled(False)
                    replay_previous.set_enabled(False)
                    replay_next.set_enabled(False)
                    replay_last.set_enabled(False)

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
        replay_frames = []
        replay_index = 0
        replay_traffic_allowed = False
        replay_selection_generation = 0
        replay_transition_pending = False
        replay_timer = None

        def update_replay_controls():
            count = len(replay_frames)
            replay_timeline.props.update({"min": 0, "max": max(0, count - 1), "step": 1})
            replay_timeline.value = min(replay_index, max(0, count - 1))
            replay_timeline.set_enabled(count > 1)
            if count:
                replay_stage_name.set_text(replay_frames[replay_index]["name"])
                replay_stage_position.set_text(f"Stage {replay_index + 1} of {count}")
            else:
                replay_stage_name.set_text("No successful stages with usable floor plans.")
                replay_stage_position.set_text("No usable stages")
            playing = bool(replay_timer and replay_timer.active)
            replay_first.set_enabled(count > 1 and replay_index > 0)
            replay_previous.set_enabled(count > 1 and replay_index > 0)
            replay_next.set_enabled(count > 1 and replay_index < count - 1)
            replay_last.set_enabled(count > 1 and replay_index < count - 1)
            replay_play.set_enabled(count > 1 and not playing)
            replay_pause.set_enabled(playing)
            replay_interval.set_enabled(count > 1)
            animate_replay.set_enabled(count > 1)
            replay_timeline.update()
            replay_stage_name.update()
            replay_stage_position.update()

        async def pause_replay():
            if replay_timer:
                replay_timer.active = False
            update_replay_controls()

        def update_traffic_availability():
            available = current_traffic.get("available", False)
            enabled = available and replay_traffic_allowed
            if not available:
                traffic_message.set_text(current_traffic.get("message", ""))
            elif not replay_traffic_allowed:
                traffic_message.set_text("Traffic overlays apply only to the evaluated floor-plan stage.")
            traffic_message.set_visibility(not available or not replay_traffic_allowed)
            show_paths.set_enabled(enabled)
            show_heatmap.set_enabled(enabled)
            heatmap_controls.set_visibility(enabled and show_heatmap.value)
            heatmap_opacity.set_enabled(enabled and show_heatmap.value)
            heatmap_spread.set_enabled(enabled and show_heatmap.value)
            route_picker.set_enabled(enabled)
            color_picker.set_enabled(enabled)
            mute_rooms.set_enabled(enabled and (show_paths.value or show_heatmap.value))
            highlight_route.set_enabled(
                enabled and show_paths.value and route_picker.value != "all"
            )
            score_legend.set_visibility(enabled and color_picker.value == "score")

        async def select_replay_frame(index):
            nonlocal replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            if not replay_frames:
                return
            next_index = max(0, min(int(index), len(replay_frames) - 1))
            animated = animate_replay.value and next_index != replay_index
            replay_index = next_index
            replay_selection_generation += 1
            selection = replay_selection_generation
            frame = replay_frames[replay_index]
            traffic_allowed = frame["traffic_eligible"]
            replay_traffic_allowed = False if animated else traffic_allowed
            replay_transition_pending = animated
            update_replay_controls()
            update_traffic_availability()
            sent = False
            if animated:
                try:
                    result = await ui.run_javascript(
                        f"import({json.dumps(viewer_url)}).then(module => "
                        f"module.transitionTo(getHtmlElement({viewport.id}),"
                        f"{json.dumps(frame['payload'], allow_nan=False)},500))",
                        timeout=5.0,
                    )
                    if selection != replay_selection_generation:
                        return
                    sent = result is not False
                    if not sent:
                        sent = await update_viewer(frame["payload"], preserve_camera=True)
                    elif isinstance(result, dict):
                        payload_status.set_text(
                            f"Payload received | {result.get('rooms', 0)} rooms | "
                            f"{result.get('walls', 0)} walls | {result.get('openings', 0)} openings"
                        )
                except (TypeError, ValueError, RuntimeError, TimeoutError) as exc:
                    if selection != replay_selection_generation:
                        return
                    result_status.set_text(f"Could not animate replay frame: {exc}")
                    sent = await update_viewer(frame["payload"], preserve_camera=True)
            else:
                sent = await update_viewer(frame["payload"], preserve_camera=True)
            if selection != replay_selection_generation:
                return
            replay_transition_pending = False
            if sent:
                replay_traffic_allowed = traffic_allowed
                update_traffic_availability()
                await change_traffic()

        async def advance_replay():
            if replay_transition_pending:
                return
            if replay_index >= len(replay_frames) - 1:
                await pause_replay()
                return
            await select_replay_frame(replay_index + 1)
            if replay_index >= len(replay_frames) - 1:
                await pause_replay()

        async def play_replay():
            if len(replay_frames) < 2 or replay_timer is None:
                return
            if replay_index >= len(replay_frames) - 1:
                await select_replay_frame(0)
            replay_timer.interval = replay_interval.value
            replay_timer.active = True
            update_replay_controls()

        def change_replay_interval(event):
            replay_interval_label.set_text(f"Playback interval: {event.value:.1f} s")
            if replay_timer:
                replay_timer.interval = event.value

        def clear_replay():
            nonlocal replay_frames, replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            replay_selection_generation += 1
            replay_frames = []
            replay_index = 0
            replay_traffic_allowed = False
            replay_transition_pending = False
            update_replay_controls()
            update_traffic_availability()

        replay_timer = ui.timer(1.5, advance_replay, active=False)

        def update_traffic_controls(data):
            nonlocal current_traffic
            current_traffic = data
            available = data.get("available", False)
            if not available:
                show_paths.value = False
                show_heatmap.value = False
            options = {"all": "All routes"}
            options.update({str(i): route["name"] for i, route in enumerate(data.get("routes", []))})
            route_picker.options = options
            route_picker.value = "all"
            route_picker.update()
            route_detail.set_text("")
            score_legend.set_visibility(available and color_picker.value == "score")
            update_traffic_availability()

        def update_route_detail():
            selected = route_picker.value
            routes = current_traffic.get("routes", [])
            route = (routes[int(selected)] if selected is not None and str(selected).isdigit()
                     and int(selected) < len(routes) else None)
            active = (current_traffic.get("available", False) and replay_traffic_allowed
                      and (show_paths.value or show_heatmap.value))
            update_traffic_availability()
            heatmap_controls.set_visibility(current_traffic.get("available", False) and show_heatmap.value)
            heatmap_opacity.set_enabled(current_traffic.get("available", False) and show_heatmap.value)
            heatmap_spread.set_enabled(current_traffic.get("available", False) and show_heatmap.value)
            highlight_route.set_enabled(active and show_paths.value and route is not None)
            if not route or not replay_traffic_allowed:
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
            score_legend.set_visibility(
                replay_traffic_allowed and color_picker.value == "score"
                and current_traffic.get("available", False)
            )

        async def change_traffic(_event=None):
            update_route_detail()
            await viewer_control("setTraffic", {
                "visible": replay_traffic_allowed and show_paths.value,
                "heatmap": replay_traffic_allowed and show_heatmap.value,
                "opacity": heatmap_opacity.value / 100,
                "spread": heatmap_spread.value,
                "route": route_picker.value,
                "colorBy": color_picker.value,
                "muteRooms": mute_rooms.value,
                "highlight": replay_traffic_allowed and highlight_route.value,
            })

        async def update_viewer(payload, *, preserve_camera=False):
            try:
                options = '{"preserveCamera":true}' if preserve_camera else "{}"
                result = await ui.run_javascript(
                    f"import({json.dumps(viewer_url)}).then(module => "
                    f"module.update(getHtmlElement({viewport.id}),"
                    f"{json.dumps(payload, allow_nan=False)},{options}))"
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
            nonlocal replay_frames, replay_index, replay_traffic_allowed, replay_selection_generation
            nonlocal replay_transition_pending
            replay_selection_generation += 1
            replay_transition_pending = False
            if record is None or case_picker.value is None:
                result_status.set_text("Select a saved run and case.")
                clear_replay()
                update_traffic_controls({"available": False, "message": "Select a saved case.", "routes": []})
                await update_viewer(None)
                return

            cases = record.get("cases") or []
            index = case_picker.value
            if not isinstance(index, int) or not 0 <= index < len(cases):
                result_status.set_text("The selected case is unavailable.")
                clear_replay()
                update_traffic_controls({"available": False, "message": "Selected case is unavailable.", "routes": []})
                await update_viewer(None)
                return
            case = cases[index]
            name = str(case.get("name") or f"Case {index + 1}")
            try:
                frames = _replay_frames(record, case)
                if not frames:
                    result_status.set_text(
                        f"{name} has no successful stage with a usable floor plan."
                    )
                    clear_replay()
                    update_traffic_controls({"available": False,
                                              "message": "No usable stage floor plans are available.",
                                              "routes": []})
                    await update_viewer(None)
                    return
                replay_frames = frames
                replay_index = len(frames) - 1
                evaluated_stage = (OPENING_STAGE if case.get("scoring_basis") == "openings"
                                   else "Post-process")
                payload = frames[-1]["payload"]
                traffic = traffic_payload(case, payload.get("rooms", []), payload)
                traffic["units"] = payload.get("units", 10)
                for frame in frames:
                    frame["traffic_eligible"] = (
                        frame.get("stage_name", frame["name"]) == evaluated_stage
                        and traffic.get("available", False)
                    )
                    frame["payload"]["traffic"] = (
                        traffic if frame["traffic_eligible"] else {
                            "available": False,
                            "message": "Traffic overlays apply only to the evaluated floor-plan stage.",
                            "routes": [], "units": traffic["units"],
                        }
                    )
                replay_traffic_allowed = frames[-1]["traffic_eligible"]
                update_replay_controls()
                update_traffic_controls(traffic)
                sent = await update_viewer(payload)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                result_status.set_text(f"Saved floor-plan data is invalid: {exc}")
                clear_replay()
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
            await pause_replay()
            clear_replay()
            load_generation += 1
            generation = load_generation
            if run_id is None:
                record = None
                case_picker.options = {}
                case_picker.value = None
                case_picker.update()
                result_status.set_text("Select a saved run and case.")
                update_traffic_controls({
                    "available": False, "message": "Select a saved case.", "routes": [],
                })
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
            await pause_replay()
            await render_case()

        async def select_replay_timeline(event):
            await select_replay_frame(event.value)

        async def replay_first_stage():
            await select_replay_frame(0)

        async def replay_previous_stage():
            await select_replay_frame(replay_index - 1)

        async def replay_next_stage():
            await select_replay_frame(replay_index + 1)

        async def replay_last_stage():
            await select_replay_frame(len(replay_frames) - 1)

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

        replay_timeline.on_value_change(select_replay_timeline)
        replay_first.on_click(replay_first_stage)
        replay_previous.on_click(replay_previous_stage)
        replay_play.on_click(play_replay)
        replay_pause.on_click(pause_replay)
        replay_next.on_click(replay_next_stage)
        replay_last.on_click(replay_last_stage)
        replay_interval.on_value_change(change_replay_interval)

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
