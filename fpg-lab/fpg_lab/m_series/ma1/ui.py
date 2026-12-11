"""Setup and inspection for saved hint-map solver runs."""

import json

from nicegui import run, ui

from .flow import prepare, retry, start
from .export import export_stage
from .hint_maps import (
    delete_hint_map,
    import_hint_map,
    load_hint_maps,
    save_variant,
    update_hint_map,
    validate_editor_document,
)
from fpg_lab.ui.components import (
    action_button,
    editor_value,
    json_panel,
    notify_error,
    set_editor,
    shell,
)
from .canvas import HintCanvas, ResultCanvas, install
from .post_process_view import PostProcessView
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization import figures


async def main_page(runtime, *, standalone=False):
    shell("M-A-1 - Setup", compact=True, back_link=None if standalone else "/",
          show_shared_navigation=not standalone)
    install()
    await ui.context.client.connected()
    maps = await run.io_bound(load_hint_maps, runtime)
    setup = await run.io_bound(runtime.store.setup)
    profiles = await run.io_bound(runtime.store.profiles)
    state = {"name": None, "token": 0, "original": {}, "positions": {}, "busy": False,
             "valid": False, "room": None}

    def options():
        return {
            **{name: name for name in maps if name.startswith("Imported-")},
            **{name: name for name in maps if not name.startswith("Imported-")},
            **({"__all__": "All saved maps"} if len(maps) > 1 else {}),
        }

    stored = setup.get("ma1_hint_map")
    chosen = stored if stored in options() else next(iter(maps), None)

    with ui.element("div").classes("ma1-workspace"):
        with ui.column().classes("lab-setup-sidebar"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Hint maps").classes("text-base font-semibold")
                add_map = action_button("Import", icon="upload").props("dense")
            picker = ui.radio(options(), value=chosen).props("dense").classes(
                "w-full max-h-60 overflow-y-auto"
            )
            empty = ui.label("No saved maps. Import portable hint-map JSON.").classes(
                "text-sm lab-muted"
            )
            ui.separator()
            ui.label("Solver settings").classes("text-base font-semibold")
            selected = setup.get("ma1_profile")
            with ui.row().classes("w-full items-center no-wrap"):
                profile = ui.select(
                    {name: name for name in profiles},
                    value=selected if selected in profiles else next(iter(profiles)),
                    label="Local profile",
                ).classes("flex-1 min-w-0").props("dense outlined")
                edit_profile = action_button(icon="edit", role="subtle").props(
                    'dense aria-label="Edit local profile"'
                ).tooltip("Edit local profile")
            stored_count = setup.get("ma1_refinement_count", 0)
            ui.label("Refinement stages").classes("text-sm")
            refinement_count = ui.radio(
                {count: str(count) for count in range(6)},
                value=stored_count if stored_count in range(6) else 0,
            ).props("inline dense")
            seconds = ui.number(
                "Initial time limit (s)", min=0.01,
                value=setup.get("ma1_initial_time_limit"),
            ).props("dense outlined").classes("w-full")
            seed = ui.number(
                "Random seed", min=0, precision=0,
                value=setup.get("ma1_random_seed"),
            ).props("dense outlined").classes("w-full")
            ui.label("Blank time or seed uses the selected profile.").classes("text-xs lab-muted")
            retry_feasible = ui.checkbox(
                "Retry until feasible",
                value=setup.get("ma1_retry_feasible", False),
            )
            maximum_attempts = ui.number(
                "Maximum attempts", min=1, precision=0,
                value=setup.get("ma1_maximum_attempts", 10),
            ).props("dense outlined").classes("w-full")
            maximum_attempts.bind_enabled_from(retry_feasible, "value")
            feedback = ui.label().classes("text-sm whitespace-pre-wrap")
            with ui.row().classes("w-full items-center"):
                validate_button = action_button("Validate").props("dense outline")
                launch = action_button("Run", role="main").classes("flex-1")
            history_button = action_button("Run history", role="subtle", icon="history").props("dense")

        with ui.column().classes("lab-setup-main ma1-canvas-panel"):
            with ui.row().classes("w-full items-center justify-between gap-2"):
                with ui.column().classes("gap-0"):
                    title = ui.label("Hint map editor").classes("text-base font-semibold")
                    metadata = ui.label().classes("text-xs lab-muted")
                with ui.row().classes("items-center gap-2"):
                    remove = action_button("Delete", role="danger", icon="delete_outline").props(
                        "dense flat"
                    )
                    discard = action_button("Discard edits", role="subtle").props("dense")
                    save = action_button("Save as new", icon="content_copy").props("dense outline")
                    update = action_button("Update", role="main", icon="save").props("dense")
            with ui.row().classes("w-full items-center gap-2"):
                room_picker = ui.select({}, label="Room", clearable=True).props(
                    "dense outlined"
                ).classes("min-w-36 flex-1")
                moves = []
                for icon, dx, dy, label in (
                    ("arrow_back", -1, 0, "Move left"),
                    ("arrow_upward", 0, 1, "Move toward back"),
                    ("arrow_downward", 0, -1, "Move toward front"),
                    ("arrow_forward", 1, 0, "Move right"),
                ):
                    moves.append(
                        action_button(
                            icon=icon, role="subtle",
                            on_click=lambda dx=dx, dy=dy: canvas.nudge(dx, dy),
                        ).props(f'dense aria-label="{label}"').tooltip(label)
                    )
                ui.space()
                for icon, action, label in (
                    ("remove", "out", "Zoom out"), ("add", "in", "Zoom in"),
                    ("fit_screen", "fit", "Fit floor"),
                ):
                    action_button(
                        icon=icon, role="subtle", on_click=lambda action=action: canvas.camera(action)
                    ).props(f'dense aria-label="{label}"').tooltip(label)
            canvas = HintCanvas(lambda event: edited(event))
            with ui.row().classes("w-full items-center justify-between gap-2"):
                draft_status = ui.label().classes("text-sm")
                ui.label("Drag a point to move · Wheel to zoom · Drag background to pan").classes(
                    "text-xs lab-muted"
                )

    with ui.dialog() as import_dialog, ui.card().classes("w-[52rem] max-w-full"):
        ui.label("Import hint map").classes("text-lg font-semibold")
        paste = ui.textarea("Portable hint-map JSON").props("outlined rows=12").classes("w-full")
        import_error = ui.label().classes("text-sm text-rose-300 whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=import_dialog.close)
            import_button = action_button("Import", role="main")

    with ui.dialog() as delete_dialog, ui.card().classes("w-[28rem] max-w-full"):
        ui.label("Delete hint map?").classes("text-lg font-semibold")
        delete_message = ui.label().classes("text-sm whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=delete_dialog.close)
            confirm_delete = action_button("Delete", role="danger")

    with ui.dialog() as history_dialog, ui.card().classes("w-[32rem] max-h-[80vh] overflow-auto"):
        ui.label("Recent runs").classes("text-lg font-semibold")
        records = await run.io_bound(runtime.store.history)
        if not records:
            ui.label("No saved runs yet.").classes("lab-muted")
        for run_id, status in records:
            ui.link(f"Run #{run_id} · {status}", f"/experiments/ma1/runs/{run_id}")
        action_button("Close", role="subtle", on_click=history_dialog.close)

    with ui.dialog() as profile_dialog, ui.card().classes("w-[64rem] max-w-full"):
        ui.label("Local configuration").classes("text-lg font-semibold")
        profile_name = ui.input("Profile name").props("outlined dense").classes("w-full")
        profile_editor = ui.json_editor({"content": {"json": {}}}).classes(
            "nicegui-json-editor w-full h-[55vh]"
        )
        profile_error = ui.label().classes("text-sm text-rose-300 whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=profile_dialog.close)
            save_profile = action_button("Save", role="main")

    profile_draft = {"name": None, "expected": None}

    async def open_profile():
        try:
            name = profile.value
            document = await run.io_bound(runtime.store.profile, name)
            profile_draft.update(name=name, expected=document)
            profile_name.value = name
            set_editor(profile_editor, document)
            profile_error.set_text("")
            profile_dialog.open()
        except Exception as exc:
            notify_error(exc)

    async def persist_profile():
        save_profile.disable()
        try:
            payload = await editor_value(profile_editor)
            name = (profile_name.value or "").strip()
            expected = profile_draft["expected"] if name == profile_draft["name"] else None
            name = await run.io_bound(runtime.save_profile, name, payload, expected)
            updated = await run.io_bound(runtime.store.profiles)
            profiles.clear()
            profiles.update(updated)
            profile.set_options({key: key for key in profiles}, value=name)
            await run.io_bound(runtime.store.set_setup, "ma1_profile", name)
            profile_dialog.close()
            ui.notify(f"Saved local profile {name}", type="positive")
        except Exception as exc:
            profile_error.set_text(str(exc))
        finally:
            save_profile.enable()

    def dirty():
        return state["positions"] != state["original"]

    def sync():
        editing, busy = dirty(), state["busy"]
        picker.set_enabled(not editing and not busy)
        add_map.set_enabled(not editing and not busy)
        profile.set_enabled(not busy)
        edit_profile.set_enabled(not busy)
        launch.set_enabled(state["valid"] and not editing and not busy)
        validate_button.set_enabled(state["valid"] and not editing and not busy)
        save.set_enabled(editing and not busy)
        update.set_enabled(editing and not busy)
        remove.set_enabled(state["name"] in maps and not busy)
        discard.set_enabled(editing and not busy)
        room_picker.set_enabled(bool(state["original"]) and not busy)
        for button in moves:
            button.set_enabled(state["room"] is not None and not busy)
        empty.set_visibility(not maps)
        draft_status.set_text(
            "Unsaved edits · Update, save as new or discard" if editing
            else "Grid snap enabled" if state["original"] else ""
        )
        draft_status.classes(
            add="text-amber-300" if editing else "lab-muted",
            remove="lab-muted" if editing else "text-amber-300",
        )
        canvas.lock(busy)

    def show_selection(name, *, force=False):
        if state["name"] == name and not force:
            return
        state.update(name=name, token=state["token"] + 1, original={}, positions={},
                     room=None, valid=False)
        runtime.store.set_setup("ma1_hint_map", name)
        feedback.set_text("")
        room_picker.set_options({}, value=None)
        title.set_text(name if name in maps else "Hint map editor")
        metadata.set_text("")
        document = maps.get(name)
        if name == "__all__":
            metadata.set_text(f"{len(maps)} independent solver cases")
            try:
                for value in maps.values():
                    validate_editor_document(value)
                state["valid"] = bool(maps)
            except Exception as exc:
                feedback.set_text(str(exc))
            canvas.show(None, state["token"], "Select an individual map to edit its hints")
        elif document is None:
            canvas.show(None, state["token"])
        else:
            try:
                spec = validate_editor_document(document)
                points = document["candidate"]["points"]
                positions = {p["room_id"]: [p["x"], p["y"]] for p in points}
                state.update(original=positions, positions=dict(positions), valid=True)
                units = document["project_units_per_meter"]
                grid = document["candidate"]["grid"]["x_positions"]
                metadata.set_text(
                    f"{spec.floor.width / units:g} × {spec.floor.length / units:g} m · "
                    f"{len(points)} hints · {grid[1] - grid[0]:g} u grid"
                )
                room_picker.set_options(
                    {p["room_id"]: p["room_id"].replace("_", " ").title() for p in points},
                    value=None,
                )
                canvas.show(document, state["token"])
            except Exception as exc:
                feedback.set_text(f"Incompatible hint map: {exc}")
                canvas.show(None, state["token"], "This hint map is incompatible")
        sync()

    def edited(event):
        if event.get("token") != state["token"] or state["busy"] or not state["original"]:
            return
        positions = event.get("positions")
        if not isinstance(positions, dict) or set(positions) != set(state["original"]):
            return
        state["positions"] = positions
        state["room"] = event.get("room")
        if room_picker.value != state["room"]:
            room_picker.value = state["room"]
        sync()

    def select_room(event):
        state["room"] = event.value
        canvas.select_room(event.value)
        for button in moves:
            button.set_enabled(event.value is not None and not state["busy"])

    def pick(event):
        if dirty() or state["busy"]:
            if picker.value != state["name"]:
                picker.value = state["name"]
            return
        show_selection(event.value)

    async def reload_maps(name):
        saved_maps = await run.io_bound(load_hint_maps, runtime)
        maps.clear()
        maps.update(saved_maps)
        if name not in options():
            name = next(iter(maps), None)
        show_selection(name, force=True)
        picker.set_options(options(), value=name)

    def set_busy(value):
        state["busy"] = value
        sync()

    async def do_import():
        if state["busy"] or dirty():
            return
        import_error.set_text("")
        import_button.disable()
        set_busy(True)
        try:
            name = await run.io_bound(import_hint_map, runtime, json.loads(paste.value or ""))
            await reload_maps(name)
            paste.value = ""
            import_dialog.close()
            ui.notify(f"Imported {name}")
        except Exception as exc:
            import_error.set_text(str(exc))
        finally:
            import_button.enable()
            set_busy(False)

    async def save_edits(operation):
        if not dirty() or state["busy"]:
            return
        set_busy(True)
        try:
            name = await run.io_bound(
                operation, runtime, state["name"], state["positions"], maps[state["name"]]
            )
            await reload_maps(name)
            ui.notify(f"Saved {name}", type="positive")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def save_as_new():
        await save_edits(save_variant)

    async def update_existing():
        await save_edits(update_hint_map)

    def request_delete():
        if state["busy"] or state["name"] not in maps:
            return
        delete_message.set_text(
            f"Delete {state['name']}? Saved runs and other hint maps will not be affected."
            + (" Unsaved edits will be discarded." if dirty() else "")
        )
        delete_dialog.open()

    async def do_delete():
        name = state["name"]
        if state["busy"] or name not in maps:
            return
        delete_dialog.close()
        set_busy(True)
        try:
            await run.io_bound(delete_hint_map, runtime, name, maps[name])
            await reload_maps(None)
            ui.notify(f"Deleted {name}")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    def discard_edits():
        if not state["busy"]:
            show_selection(state["name"], force=True)

    def arguments():
        if not state["valid"] or dirty():
            raise ValueError("Select a valid saved map or save/discard your edits")
        return (
            runtime,
            None if state["name"] == "__all__" else state["name"],
            refinement_count.value,
            profile.value,
            seconds.value,
            int(seed.value) if seed.value is not None else None,
            retry_feasible.value,
            maximum_attempts.value,
        )

    async def validate():
        if state["busy"]:
            return
        set_busy(True)
        try:
            await run.io_bound(prepare, *arguments())
            feedback.set_text("Configuration and selected maps are valid.")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def submit():
        if state["busy"]:
            return
        set_busy(True)
        try:
            run_id = await run.io_bound(start, *arguments())
            ui.navigate.to(f"/experiments/ma1/runs/{run_id}")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    for element, key in (
        (profile, "ma1_profile"),
        (refinement_count, "ma1_refinement_count"),
        (seconds, "ma1_initial_time_limit"),
        (seed, "ma1_random_seed"),
        (retry_feasible, "ma1_retry_feasible"),
        (maximum_attempts, "ma1_maximum_attempts"),
    ):
        element.on_value_change(lambda event, key=key: runtime.store.set_setup(key, event.value))
    edit_profile.on_click(open_profile)
    save_profile.on_click(persist_profile)
    add_map.on_click(import_dialog.open)
    import_button.on_click(do_import)
    save.on_click(save_as_new)
    update.on_click(update_existing)
    remove.on_click(request_delete)
    confirm_delete.on_click(do_delete)
    discard.on_click(discard_edits)
    picker.on_value_change(pick)
    room_picker.on_value_change(select_room)
    validate_button.on_click(validate)
    launch.on_click(submit)
    history_button.on_click(history_dialog.open)
    show_selection(chosen, force=True)


async def run_page(runtime, experiment_id, *, standalone=False):
    state = {"record": None, "case": None, "stage": None}
    if standalone:
        shell(None, show_shared_navigation=False)
    workspace = ResultWorkspace(
        f"M-A-1 run #{experiment_id}",
        back_link="/experiments/ma1",
        views=("Canvas", "Scores", "Diagnostics", "Post Process"),
        with_shell=not standalone,
    )
    install()
    with workspace.main("Canvas").classes("ma1-result-pane"):
        with ui.row().classes("w-full items-center justify-between gap-2"):
            with ui.column().classes("gap-0"):
                canvas_title = ui.label("Floor plan").classes("text-base font-semibold")
                canvas_meta = ui.label().classes("text-xs lab-muted")
            with ui.row().classes("items-center gap-2"):
                grid_toggle = ui.checkbox("Grid", value=True).props("dense")
                recess_toggle = ui.checkbox("Recesses", value=True).props("dense")
                recess_toggle.set_visibility(False)
                for icon, action, label in (
                    ("remove", "out", "Zoom out"), ("add", "in", "Zoom in"),
                    ("fit_screen", "fit", "Fit floor"),
                ):
                    action_button(
                        icon=icon, role="subtle",
                        on_click=lambda action=action: canvas.camera(action),
                    ).props(f'dense aria-label="{label}"').tooltip(label)
        canvas = ResultCanvas()
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Hover over a room for details").classes("text-xs lab-muted")
            ui.label("Wheel to zoom · Drag to pan").classes("text-xs lab-muted")
    repair_view = PostProcessView(workspace)
    with workspace.main("Scores"):
        scores = ui.column().classes("w-full")
    with workspace.main("Diagnostics"):
        diagnostics = ui.column().classes("w-full")
    with workspace.controls:
        status = ui.label("Loading…")
        ui.label("Cases").classes("font-semibold text-sm")
        case_picker = ui.radio({}).props("dense").classes("w-full max-h-48 overflow-auto")
        stage_label = ui.label("Stage").classes("font-semibold text-sm")
        stage_picker = ui.radio({}, value=None).props("dense").classes("w-full")
        copy_button = action_button("Copy floor plan", role="subtle").props("flat dense")
        copy_button.disable()
        terminate = action_button("Terminate run", role="danger").props("outline dense")
        retry_button = action_button("Retry run", role="main").props("dense")
    with workspace.context("Canvas"):
        details = ui.column().classes("w-full")

    def render():
        item = state["record"]
        if not item:
            return
        cases = item["cases"]
        status.set_text(f"{item['status']} · {len(cases)} / {len(item['snapshot']['maps'])} cases")
        terminate.set_enabled(item["status"] in ("queued", "running", "termination_requested"))
        retry_button.set_enabled(
            item["status"] not in ("queued", "running", "termination_requested")
        )
        case_picker.options = {i: case["name"] for i, case in enumerate(cases)}
        if case_picker.value not in case_picker.options:
            case_picker.value = 0 if cases else None
        case_picker.update()
        case = cases[case_picker.value] if case_picker.value is not None else None
        stages = case["stages"] if case else []
        stage_picker.options = {stage["name"]: stage["name"] for stage in stages}
        if stage_picker.value not in stage_picker.options:
            stage_picker.value = stages[0]["name"] if stages else None
        stage_label.set_visibility(bool(stages) and workspace.active_view != "Post Process")
        stage_picker.set_visibility(bool(stages) and workspace.active_view != "Post Process")
        copy_button.set_visibility(workspace.active_view != "Post Process")
        stage_picker.update()
        stage = next((entry for entry in stages if entry["name"] == stage_picker.value), None)
        state["case"], state["stage"] = case, stage
        data = stage["data"] if stage else {}
        plan = (data.get("result") or {}).get("floor_plan")
        copy_button.set_enabled(bool(plan))
        scoring = (case.get("scoring") or {}) if case else {}
        scoring_details = scoring.get("details") or {}
        document = item["snapshot"]["maps"].get(case["name"]) if case else None
        if workspace.active_view == "Post Process":
            repair_view.update(case, document)
        canvas_title.set_text(stage["name"] if stage else "Floor plan")
        canvas_meta.set_text(case["name"] if case else "")
        is_post = bool(plan and stage and stage["name"] == "Post-process")
        recess_toggle.set_visibility(is_post)
        canvas.show_plan(
            plan,
            document,
            case["name"] if case else None,
            scoring_details if is_post else {},
            message="No floor plan available for this stage" if case else "Waiting for a case",
        )
        details.clear()
        with details:
            if case:
                if case["status"] == "running" and case.get("current_attempt"):
                    ui.label(f"Generation attempt {case['current_attempt']}")
                score = ((case.get("scoring") or {}).get("result") or {}).get("total_score")
                score_text = f"{score:.2f}" if isinstance(score, (float, int)) else "—"
                ui.label(
                    f"{case['status']} · Score {score_text} · {case.get('duration_ms', 0) / 1000:.2f} s"
                )
                if case.get("error"):
                    ui.label(f"{case['error']['stage']}: {case['error']['message']}").classes(
                        "text-amber-300"
                    )
            else:
                ui.label("Waiting for a case.")
            if item.get("error"):
                ui.label(item["error"]["message"]).classes("text-rose-300")
        scores.clear()
        with scores:
            if case and case.get("scoring"):
                ui.plotly(figures.score_breakdown(scoring_details)).classes("w-full h-[32rem]")
                json_panel("Scoring details", case["scoring"])
            else:
                ui.label("No score recorded.")
        diagnostics.clear()
        with diagnostics:
            json_panel("Run snapshot", item["snapshot"])
            if case:
                json_panel("Case and stage diagnostics", case)

    async def refresh():
        try:

            item = await run.io_bound(runtime.store.read_run, experiment_id)
            if item != state["record"]:
                state["record"] = item
                render()
            if item["status"] not in ("queued", "running", "termination_requested"):
                timer.deactivate()
        except Exception as exc:
            timer.deactivate()
            notify_error(exc)

    async def stop():
        try:
            await run.io_bound(runtime.store.request_stop, experiment_id)
            timer.activate()
        except Exception as exc:
            notify_error(exc)

    async def rerun():
        try:
            new_run_id = await run.io_bound(retry, runtime, experiment_id)
            ui.navigate.to(f"/experiments/ma1/runs/{new_run_id}")
        except Exception as exc:
            notify_error(exc)

    async def copy_floor_plan():
        try:
            document = export_stage(state["record"], state["case"], state["stage"])
            await ui.run_javascript(
                f"navigator.clipboard.writeText({json.dumps(json.dumps(document))})"
            )
            ui.notify("Floor plan copied")
        except Exception as exc:
            notify_error(exc)

    workspace.on_view_change = lambda _: render()
    grid_toggle.on_value_change(lambda event: canvas.set_layer("grid", event.value))
    recess_toggle.on_value_change(lambda event: canvas.set_layer("recesses", event.value))
    case_picker.on_value_change(lambda _: render())
    stage_picker.on_value_change(lambda _: render())
    terminate.on_click(stop)
    retry_button.on_click(rerun)
    copy_button.on_click(copy_floor_plan)
    await ui.context.client.connected()
    timer = ui.timer(1, refresh, immediate=False)
    await refresh()
