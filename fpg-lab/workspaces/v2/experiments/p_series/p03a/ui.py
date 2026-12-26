"""Requirements-driven setup and stage inspection for P-03-A."""
import asyncio
import json
from copy import deepcopy

from infrastructure.visualization.floor_plan import install
from nicegui import run, ui

from experiments.p_series.plan_view import ResultCanvas
from fpg_lab.ui.components import (
    action_button,
    editor_value,
    json_panel,
    notify_error,
    set_editor,
    shell,
)
from fpg_lab.ui.result_layout import ResultWorkspace

from .configuration import default_profile
from .diagnostics import analyze_run, diagnostic_target, solver_outcomes
from .evaluation_view import EvaluationView
from .export import export_stage
from .flow import prepare, retry, start
from .opening_view import OpeningView
from .openings import OPENING_STAGE
from .post_process_view import PostProcessView
from .sizing import SIZE_CATEGORIES


def _completion_sound(previous_status, current_status):
    if previous_status not in ("queued", "running", "termination_requested"):
        return None
    return {"completed": "success", "failed": "failure"}.get(current_status)


async def main_page(runtime, *, standalone=False):
    shell("P-03-A - Setup", compact=True, back_link=None if standalone else "/")
    install()
    ui.query(".nicegui-content").classes("ma1-setup-root")
    await ui.context.client.connected()
    setup = await run.io_bound(runtime.store.setup)
    profiles = await run.io_bound(runtime.store.profiles)
    busy = False
    presets = await run.io_bound(runtime.store.presets)
    draft = setup.get("ma2_preset_draft") or {}
    active_name = draft.get("name")
    if active_name not in presets:
        active_name = next(iter(presets))
    saved_request = presets[active_name]
    initial_request = saved_request
    if draft.get("name") == active_name and draft.get("expected") == saved_request:
        initial_request = draft.get("request", saved_request)
    selected = setup.get("ma1_profile")
    profile_draft = {"name": None, "expected": None}

    with ui.element("div").classes("ma1-workspace"):
        with ui.column().classes("lab-setup-sidebar"):
            ui.label("Hallways").classes("text-base font-semibold")
            hallway_mode = ui.radio({"fixed": "Fixed", "random": "Random range", "solver": "Solver range"},
                                    value=setup.get("ma1_hallway_mode", "fixed")).props("inline dense")
            count_options = {i: str(i) for i in range(1, 11)}
            hallway_count = ui.select(count_options, value=setup.get("ma1_hallway_count", 2),
                                      label="Count").props("outlined dense").classes("w-full")
            hallway_count.bind_visibility_from(hallway_mode, "value", lambda v: v == "fixed")
            with ui.row().classes("w-full no-wrap") as hallway_range:
                hallway_min = ui.select(count_options, value=setup.get("ma1_hallway_min", 1),
                                        label="Minimum").props("outlined dense").classes("flex-1")
                hallway_max = ui.select(count_options, value=setup.get("ma1_hallway_max", 3),
                                        label="Maximum").props("outlined dense").classes("flex-1")
            hallway_range.bind_visibility_from(hallway_mode, "value", lambda v: v in ("random", "solver"))
            ui.separator()
            ui.label("Solver settings").classes("text-base font-semibold")
            with ui.row().classes("w-full items-center no-wrap"):
                profile = ui.select({name: name for name in profiles},
                                    value=selected if selected in profiles else next(iter(profiles)),
                                    label="Local profile").props("dense outlined").classes("flex-1 min-w-0")
                edit_profile = action_button(icon="edit", role="subtle").props(
                    'dense aria-label="Edit local profile"').tooltip("Edit local profile")
            with ui.row().classes("w-full no-wrap gap-2"):
                refinement_count = ui.select({n: str(n) for n in range(6)},
                                             value=setup.get("ma1_refinement_count", 0),
                                             label="Refinement stages").props("dense outlined").classes("flex-1 min-w-0")
                refinement_choice = ui.select({"a": "A", "b": "B"},
                                              value=setup.get("ma1_refinement_choice", "a"),
                                              label="Profile").props("dense outlined").classes("w-24")
            seconds = ui.number("Initial time limit (s)", min=0.01,
                                value=setup.get("ma1_initial_time_limit")).props("dense outlined").classes("w-full")
            seed = ui.number("Random seed", min=0, precision=0,
                             value=setup.get("ma1_random_seed")).props("dense outlined").classes("w-full")
            ui.label("Blank time uses the profile. Blank seed uses the profile or a generated seed.").classes("text-xs lab-muted")
            retry_feasible = ui.checkbox("Retry until feasible", value=setup.get("ma1_retry_feasible", False))
            maximum_attempts = ui.number("Maximum attempts", min=1, precision=0,
                                         value=setup.get("ma1_maximum_attempts", 10)).props("dense outlined").classes("w-full")
            maximum_attempts.bind_enabled_from(retry_feasible, "value")
            feedback = ui.label().classes("text-sm whitespace-pre-wrap")
            with ui.row().classes("w-full items-center"):
                validate_button = action_button("Preview", role="subtle").props("dense outline")
                launch = action_button("Run", role="main").classes("flex-1")
            history_button = action_button("Run history", role="subtle", icon="history").props("dense")

        with ui.column().classes("lab-setup-main ma1-canvas-panel"):
            with ui.element("div").classes("ma1-requirements-toolbar"):
                ui.label("Floor plan requirements").classes("text-base font-semibold")
                preset_picker = ui.select(list(presets), value=active_name, label="Preset").props(
                    "outlined dense").classes("w-full min-w-0")
                with ui.row().classes("items-center gap-1 ma1-preset-actions"):
                    update_preset = action_button("Save", icon="save", role="general").props("dense flat no-caps").tooltip("Update selected preset")
                    new_preset = action_button("New", icon="add", role="general").props("dense flat no-caps").tooltip("Save as a new preset")
                    delete_preset = action_button("Delete", icon="delete_outline", role="danger").props("dense flat no-caps")
                    reset = action_button("Reset", role="subtle").props("dense no-caps").tooltip("Restore saved preset")
            with ui.row().classes("w-full items-center gap-3"):
                size_picker = ui.select({size: size.title() for size in SIZE_CATEGORIES},
                                        value=initial_request.get("size", "medium"),
                                        label="House size").props("outlined dense").classes("w-40")
                ui.label("Applies to all rooms except hallways. 10 units = 1 m.").classes("text-xs lab-muted")
            request_editor = ui.json_editor({"content": {"json": {
                key: value for key, value in initial_request.items() if key != "size"
            }}}).classes(
                "nicegui-json-editor ma1-request-editor")
            with ui.column().classes("ma1-preview w-full"):
                ui.label("Preprocessing preview").classes("text-base font-semibold")
                preview = ui.column().classes("w-full")
                with preview:
                    ui.label("Preview to inspect the selected floor, hallway count and coverage.").classes("lab-muted")

    with ui.dialog().props("persistent") as preset_dialog, ui.card().classes("w-[28rem] max-w-full"):
        ui.label("New preset").classes("text-lg font-semibold")
        preset_name = ui.input("Name").props("outlined dense autofocus").classes("w-full")
        preset_error = ui.label().classes("text-sm text-rose-300 whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=preset_dialog.close).props("no-caps")
            create_preset = action_button("Save", role="main").props("no-caps")

    with ui.dialog().props("persistent") as confirm_dialog, ui.card().classes("w-[28rem] max-w-full"):
        confirm_title = ui.label().classes("text-lg font-semibold")
        confirm_message = ui.label().classes("text-sm whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=lambda: confirm_dialog.submit(False)).props("no-caps")
            confirm_action = action_button("Discard", role="danger", on_click=lambda: confirm_dialog.submit(True)).props("no-caps")

    with ui.dialog() as history_dialog, ui.card().classes("w-[32rem] max-h-[80vh] overflow-auto"):
        ui.label("Recent runs").classes("text-lg font-semibold")
        records = await run.io_bound(runtime.store.history)
        if not records:
            ui.label("No saved runs yet.").classes("lab-muted")
        for run_id, status in records:
            ui.link(f"Run #{run_id} · {status}", f"/experiments/p03a/runs/{run_id}")
        action_button("Close", role="subtle", on_click=history_dialog.close)

    with ui.dialog() as profile_dialog, ui.card().classes("w-[64rem] max-w-full"):
        ui.label("Local configuration").classes("text-lg font-semibold")
        profile_name = ui.input("Profile name").props("outlined dense").classes("w-full")
        with ui.row().classes("w-full flex-wrap gap-3"):
            grid_steps = {
                stage: ui.select([1, 2, 3], value=1, label=label)
                .props("outlined dense")
                .classes("w-52 flex-none")
                for stage, label in (("initial", "Initial grid step"),
                                     ("refinement_a", "Refinement A grid step"),
                                     ("refinement_b", "Refinement B grid step"))
            }
        with ui.row().classes("items-center"):
            zoning_enabled = ui.switch("Enable hard room zoning")
            configure_zoning = action_button("Configure Room Zoning", role="general").props("no-caps")
        ui.separator()
        ui.label("Critical evaluator · Inward Recess").classes("text-base font-semibold")
        inward_enabled = ui.checkbox("Enable evaluator")
        inward_ratio = ui.number("Maximum depth-to-width ratio", min=0.01, precision=3).props(
            "outlined dense"
        ).classes("w-full")
        inward_width = ui.number("Minimum recess width (project units)", min=0.01, precision=2).props(
            "outlined dense"
        ).classes("w-full")
        ui.label("10 project units = 1 m. The width rule applies to each entrance and detected section.").classes(
            "text-xs lab-muted"
        )
        inward_levels = ui.number(
            "Maximum recess levels (nesting and branching)", min=1, precision=0
        ).props("outlined dense").classes("w-full")
        inward_minimum_score = ui.number("Minimum passing score", min=0, max=100, precision=0).props(
            "outlined dense"
        ).classes("w-full")
        ui.separator()
        ui.label("Functional evaluator · Natural Ventilation").classes("text-base font-semibold")
        ventilation_enabled = ui.checkbox("Enable evaluator")
        ventilation_weight = ui.number("Functional weight", min=0.01, precision=2).props(
            "outlined dense"
        ).classes("w-full")
        ui.label("Grid, zoning, and evaluator controls take precedence over the JSON values when saving.").classes("text-xs lab-muted")
        profile_editor = ui.json_editor({"content": {"json": {}}}).classes(
            "nicegui-json-editor w-full h-[55vh]")
        profile_error = ui.label().classes("text-sm text-rose-300 whitespace-pre-wrap")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=profile_dialog.close)
            save_profile = action_button("Save", role="main")

    async def open_profile():
        try:
            document = await run.io_bound(runtime.store.profile, profile.value)
            profile_draft.update(name=profile.value, expected=document)
            profile_name.value = profile.value
            for stage, control in grid_steps.items():
                control.value = document["floor_plan_solver"][stage]["preparation"].get("coordinate_step", 1)
            zoning = next(item for item in document["floor_plan_solver"]["initial"]["hard_constraints"]
                          if item["key"] == "room_zoning")
            profile_draft["zoning"] = deepcopy(zoning["settings"])
            zoning_enabled.value = zoning["settings"]["enabled"]
            recess_rule = next(
                item for item in document["floor_plan_scoring"]["evaluators"]
                if item["key"] == "inward_recess"
            )
            inward_enabled.value = recess_rule["enabled"]
            inward_ratio.value = recess_rule["settings"]["max_depth_to_width_ratio"]
            inward_width.value = recess_rule["settings"]["minimum_width"]
            inward_levels.value = recess_rule["settings"]["max_recess_levels"]
            inward_minimum_score.value = recess_rule["minimum_score"]
            ventilation_rule = next(
                item for item in document["floor_plan_scoring"]["evaluators"]
                if item["key"] == "natural_ventilation"
            )
            ventilation_enabled.value = ventilation_rule["enabled"]
            ventilation_weight.value = ventilation_rule["weight"]
            set_editor(profile_editor, document)
            profile_error.set_text("")
            profile_dialog.open()
        except Exception as exc:
            notify_error(exc)

    async def persist_profile():
        save_profile.disable()
        try:
            payload = await editor_value(profile_editor)
            for stage, control in grid_steps.items():
                payload["floor_plan_solver"][stage]["preparation"]["coordinate_step"] = control.value
            zoning = deepcopy(profile_draft["zoning"])
            zoning["enabled"] = zoning_enabled.value
            constraints = payload["floor_plan_solver"]["initial"]["hard_constraints"]
            constraints[:] = [item for item in constraints if item["key"] != "room_zoning"]
            constraints.append({"key": "room_zoning", "settings": zoning})
            recess_rule = next(
                item for item in payload["floor_plan_scoring"]["evaluators"]
                if item["key"] == "inward_recess"
            )
            recess_rule["enabled"] = inward_enabled.value
            recess_rule["minimum_score"] = inward_minimum_score.value
            recess_rule["settings"].update(
                max_depth_to_width_ratio=inward_ratio.value,
                minimum_width=inward_width.value,
                max_recess_levels=int(inward_levels.value),
            )
            ventilation_rule = next(
                item for item in payload["floor_plan_scoring"]["evaluators"]
                if item["key"] == "natural_ventilation"
            )
            ventilation_rule["enabled"] = ventilation_enabled.value
            ventilation_rule["weight"] = ventilation_weight.value
            name = (profile_name.value or "").strip()
            expected = profile_draft["expected"] if name == profile_draft["name"] else None
            name = await run.io_bound(runtime.save_profile, name, payload, expected)
            updated = await run.io_bound(runtime.store.profiles)
            profile.set_options({key: key for key in updated}, value=name)
            await run.io_bound(runtime.store.set_setup, "ma1_profile", name)
            profile_dialog.close()
            ui.notify(f"Saved local profile {name}", type="positive")
        except Exception as exc:
            profile_error.set_text(str(exc))
        finally:
            save_profile.enable()

    with ui.dialog() as zoning_dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Configure Room Zoning").classes("text-lg font-semibold")
        ui.label("Room centers must stay in allowed cells. Back is at the top.").classes("text-sm lab-muted")
        zoning_room = ui.select({}, label="Room type").props("outlined dense").classes("w-full")
        zoning_grid = ui.column().classes("gap-1 items-center")
        zoning_error = ui.label().classes("text-sm text-rose-300")
        with ui.row().classes("w-full justify-end"):
            action_button("Cancel", role="subtle", on_click=zoning_dialog.close)
            zoning_save = action_button("Save", role="main")

    zoning_draft = {}

    def render_zoning():
        zoning_grid.clear()
        if not zoning_room.value:
            return
        rule = next(rule for rule in zoning_draft["rules"] if rule["room_type"] == zoning_room.value)
        selected = set(rule["prohibited"])

        def toggle(cells):
            cells = set(cells)
            updated = selected - cells if cells <= selected else selected | cells
            if len(updated) == 9:
                zoning_error.set_text("At least one cell must remain allowed.")
                return
            rule["prohibited"] = sorted(updated)
            zoning_error.set_text("")
            render_zoning()

        with zoning_grid:
            ui.label("BACK").classes("text-xs font-semibold")
            with ui.row().classes("items-center gap-1"):
                ui.label("LEFT").classes("text-xs")
                with ui.column().classes("gap-1"):
                    for row in (2, 1, 0):
                        with ui.row().classes("gap-1"):
                            for col in range(3):
                                cell = row * 3 + col
                                button = ui.button("Prohibited" if cell in selected else "Allowed",
                                                   on_click=lambda c=cell: toggle([c]))
                                button.props(f'dense no-caps aria-label="{["Front", "Middle", "Back"][row]} {["left", "center", "right"][col]}: {"prohibited" if cell in selected else "allowed"}"').classes(
                                    "w-24 " + ("bg-red-800 text-white" if cell in selected else "bg-green-800 text-white"))
                            ui.button("Row", on_click=lambda r=row: toggle(range(r * 3, r * 3 + 3))).props("dense flat no-caps")
                    with ui.row().classes("gap-1"):
                        for col in range(3):
                            ui.button("Column", on_click=lambda c=col: toggle((c, c + 3, c + 6))).props("dense flat no-caps").classes("w-24")
                ui.label("RIGHT").classes("text-xs")
            ui.label("FRONT").classes("text-xs font-semibold")
            with ui.row():
                ui.button("Clear room", on_click=lambda: clear_room()).props("dense flat no-caps")
                ui.button("Restore defaults", on_click=restore_zoning).props("dense flat no-caps")

    def clear_room():
        next(rule for rule in zoning_draft["rules"] if rule["room_type"] == zoning_room.value)["prohibited"] = []
        zoning_error.set_text("")
        render_zoning()

    def restore_zoning():
        default = default_profile(layered=True)
        use = next(item for item in default["floor_plan_solver"]["initial"]["hard_constraints"] if item["key"] == "room_zoning")
        zoning_draft["rules"] = deepcopy(use["settings"]["rules"])
        zoning_error.set_text("")
        render_zoning()

    def open_zoning():
        zoning_draft.clear()
        zoning_draft.update(deepcopy(profile_draft["zoning"]))
        options = {rule["room_type"]: rule["room_type"].replace("_", " ").title() for rule in zoning_draft["rules"]}
        zoning_room.set_options(options, value=next(iter(options)))
        zoning_error.set_text("")
        render_zoning()
        zoning_dialog.open()

    def save_zoning():
        profile_draft["zoning"] = deepcopy(zoning_draft)
        zoning_dialog.close()

    zoning_room.on_value_change(lambda _: render_zoning())
    configure_zoning.on_click(open_zoning)
    zoning_save.on_click(save_zoning)

    def set_busy(value):
        nonlocal busy
        busy = value
        for element in (validate_button, launch, preset_picker, size_picker, update_preset, new_preset, reset):
            element.set_enabled(not value)
        delete_preset.set_enabled(not value and len(presets) > 1)

    def clear_preview():
        preview.clear()
        with preview:
            ui.label("Preview to inspect the selected floor, hallway count and coverage.").classes("lab-muted")
        feedback.set_text("")

    async def persist_draft(request):
        await run.io_bound(runtime.store.set_setup, "ma2_preset_draft", {
            "name": active_name, "request": request, "expected": saved_request,
        })

    async def load_preset(name):
        nonlocal active_name, saved_request, presets
        presets = await run.io_bound(runtime.store.presets)
        if name not in presets:
            name = next(iter(presets))
        active_name, saved_request = name, presets[name]
        preset_picker.set_options(list(presets), value=name)
        size_picker.set_value(saved_request["size"])
        set_editor(request_editor, {key: value for key, value in saved_request.items() if key != "size"})
        clear_preview()
        await persist_draft(saved_request)

    async def confirm(title, message, action):
        confirm_title.set_text(title)
        confirm_message.set_text(message)
        confirm_action.set_text(action)
        return await confirm_dialog

    async def current_request():
        request = await editor_value(request_editor)
        if not isinstance(request, dict) or "size" in request:
            raise ValueError("Set house size using the selector, not the requirements JSON")
        return {"size": size_picker.value, **request}

    async def has_edits():
        try:
            return await current_request() != saved_request
        except Exception:
            # Invalid/incomplete JSON must not be discarded silently either.
            return True

    async def switch_preset(event):
        name = event.value
        if busy or name == active_name or name is None:
            return
        set_busy(True)
        try:
            if await has_edits() and not await confirm(
                "Discard changes?", f"Unsaved edits to {active_name!r} will be discarded.", "Discard"
            ):
                preset_picker.set_value(active_name)
                return
            await load_preset(name)
        except Exception as exc:
            preset_picker.set_value(active_name)
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def save_selected():
        if busy:
            return
        set_busy(True)
        try:
            request = await current_request()
            await run.io_bound(runtime.store.save_preset, active_name, request, saved_request)
            await load_preset(active_name)
            ui.notify(f"Updated {active_name}", type="positive")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    def open_new():
        preset_name.set_value("")
        preset_error.set_text("")
        preset_dialog.open()

    async def save_new():
        if busy:
            return
        set_busy(True)
        create_preset.disable()
        try:
            request = await current_request()
            name = (preset_name.value or "").strip()
            await run.io_bound(runtime.store.save_preset, name, request)
            await load_preset(name)
            preset_dialog.close()
            ui.notify(f"Created {name}", type="positive")
        except Exception as exc:
            preset_error.set_text(str(exc))
        finally:
            create_preset.enable()
            set_busy(False)

    async def remove_selected():
        if busy:
            return
        set_busy(True)
        try:
            if not await confirm("Delete preset?", f"Delete {active_name!r} and its saved requirements?", "Delete"):
                return
            await run.io_bound(runtime.store.delete_preset, active_name, saved_request)
            await load_preset(active_name)
            ui.notify("Preset deleted", type="positive")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def reset_request():
        if busy:
            return
        set_busy(True)
        try:
            if await has_edits() and not await confirm(
                "Reset requirements?", "Discard unsaved edits and restore the saved preset?", "Reset"
            ):
                return
            await load_preset(active_name)
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def arguments():
        request = await current_request()
        await persist_draft(request)
        if seed.value is not None and int(seed.value) != seed.value:
            raise ValueError("Random seed must be a whole number")
        return dict(
            request=request, hallway_mode=hallway_mode.value,
            hallway_count=hallway_count.value, hallway_min=hallway_min.value,
            hallway_max=hallway_max.value, refinement_rounds=refinement_count.value,
            refinement_choice=refinement_choice.value,
            configuration_id=profile.value, initial_time_limit=seconds.value,
            random_seed=int(seed.value) if seed.value is not None else None,
            retry_until_feasible=retry_feasible.value, maximum_attempts=maximum_attempts.value,
        )

    async def validate():
        if busy:
            return
        set_busy(True)
        try:
            args = await arguments()
            snapshot = await run.io_bound(prepare, runtime, **args)
            coverage = snapshot["coverage"]
            floor = snapshot["input"]["specification"]["floor"]
            preview.clear()
            with preview:
                selection = snapshot["hallway_selection"]
                halls = (f"{selection['minimum']}–{selection['maximum']} hallways (solver selects)"
                         if selection["mode"] == "solver" else f"{coverage['hallway_count']} hallways")
                ui.label(f"{snapshot['input']['request']['size'].title()} · Floor: {floor['width']} × {floor['length']} units · "
                         f"{halls}").classes("font-semibold")
                ui.label(f"Required coverage {coverage['minimum_ratio']:.1%}")
                if "required_area_buffer" in coverage:
                    ui.label(f"Required buffer {coverage['required_area_buffer'] / 100:g} m² · "
                             f"Additional buffer {coverage['floor_area_buffer'] / 100:g} m²")
                if selection.get("reference_length") is not None:
                    ui.label(
                        f"Hallway reference: {selection['reference_length']} units length · "
                        f"{selection['reference_area_per_hallway'] / 100:g} m² each · "
                        f"{selection['reference_total_area'] / 100:g} m² total for "
                        f"{selection['candidate_count']} candidates (estimate only)"
                    ).classes("text-xs lab-muted")
                ui.label("Coverage is not a feasibility guarantee. Random selection "
                         "may differ on Run unless a seed is specified.").classes("text-xs lab-muted")
                json_panel("Prepared specification", snapshot["input"]["specification"])
            feedback.set_text("Requirements and configuration are valid.")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    async def submit():
        if busy:
            return
        set_busy(True)
        try:
            args = await arguments()
            run_id = await run.io_bound(start, runtime, **args)
            ui.navigate.to(f"/experiments/p03a/runs/{run_id}")
        except Exception as exc:
            feedback.set_text(str(exc))
        finally:
            set_busy(False)

    for element, key in (
        (profile, "ma1_profile"), (refinement_count, "ma1_refinement_count"),
        (refinement_choice, "ma1_refinement_choice"),
        (seconds, "ma1_initial_time_limit"), (seed, "ma1_random_seed"),
        (retry_feasible, "ma1_retry_feasible"), (maximum_attempts, "ma1_maximum_attempts"),
        (hallway_mode, "ma1_hallway_mode"), (hallway_count, "ma1_hallway_count"),
        (hallway_min, "ma1_hallway_min"), (hallway_max, "ma1_hallway_max"),
    ):
        element.on_value_change(lambda event, key=key: runtime.store.set_setup(key, event.value))
    size_picker.on_value_change(lambda _: clear_preview())
    preset_picker.on_value_change(switch_preset)
    update_preset.on_click(save_selected)
    new_preset.on_click(open_new)
    create_preset.on_click(save_new)
    delete_preset.on_click(remove_selected)
    reset.on_click(reset_request)
    set_busy(False)
    edit_profile.on_click(open_profile)
    save_profile.on_click(persist_profile)
    validate_button.on_click(validate)
    launch.on_click(submit)
    history_button.on_click(history_dialog.open)


async def run_page(runtime, experiment_id, *, standalone=False):
    state = {"record": None, "case": None, "stage": None, "sound_enabled": False}
    analyzing = False
    if standalone:
        shell(None)
    workspace = ResultWorkspace(
        f"P-03-A run #{experiment_id}",
        back_link="/experiments/p03a",
        views=("Canvas", "Post Process", "Openings", "Evaluation", "Diagnostics"),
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
    opening_view = OpeningView(workspace)
    evaluation_view = EvaluationView(workspace)
    with workspace.main("Diagnostics"):
        ui.label("Solver outcomes").classes("text-base font-semibold")
        outcome_rows = ui.column().classes("w-full gap-1")
        ui.separator()
        with ui.column().classes("w-full gap-2") as analysis_panel:
            ui.label("Infeasibility analysis").classes("text-base font-semibold")
            ui.label("Separate hard-only solve. Does not change the generated model or its settings.").classes("text-xs lab-muted")
            with ui.row().classes("items-center gap-2"):
                analysis_seconds = ui.number("Time limit (s)", value=30, min=0.1).props(
                    "dense outlined").classes("w-36")
                analyze_button = action_button("Analyze", role="general", icon="search").props("dense no-caps")
            analysis_progress = ui.label().classes("text-sm lab-muted")
            analysis_result = ui.column().classes("w-full gap-1")
        ui.separator()
        diagnostics = ui.column().classes("w-full")
    with workspace.controls:
        status = ui.label("Loading…").classes("text-sm lab-muted")
        sound_button = action_button("Sound alerts: off", role="subtle").props("dense outline")
        solver_status = ui.label("Solver: —").classes("text-lg font-semibold")
        solver_stage = ui.label().classes("text-xs lab-muted")
        solver_message = ui.label().classes("text-sm whitespace-normal")
        open_analysis = action_button("Analyze infeasibility", role="general", icon="search").props("dense outline no-caps")
        open_analysis.set_visibility(False)
        case_label = ui.label("Cases").classes("font-semibold text-sm")
        case_picker = ui.radio({}).props("dense").classes("w-full max-h-48 overflow-auto")
        stage_label = ui.label("Stage").classes("font-semibold text-sm")
        stage_picker = ui.radio({}, value=None).props("dense").classes("w-full")
        copy_button = action_button("Copy floor plan", role="subtle").props("flat dense")
        copy_button.disable()
        terminate = action_button("Terminate run", role="danger").props("outline dense")
        retry_button = action_button("Retry run", role="main").props("dense")
    with workspace.context("Canvas"):
        details = ui.column().classes("w-full")

    status_labels = {
        "optimal": ("Optimal", "Valid layout; optimality established for the configured objective.", "text-green-300"),
        "feasible": ("Feasible", "Valid layout found; a better one may exist.", "text-green-300"),
        "infeasible": ("Infeasible", "No solution exists under the solved model.", "text-rose-300"),
        "unknown": ("Unknown", "No solution or infeasibility proof within the search limits.", "text-amber-300"),
        "model_invalid": ("Model invalid", "OR-Tools rejected the solver model.", "text-rose-300"),
    }

    def render_solver_status(item, case):
        outcomes = solver_outcomes(case)
        last = outcomes[-1] if outcomes else None
        solver_status.classes(remove="text-green-300 text-amber-300 text-rose-300")
        if last:
            label, message, color = status_labels[last["status"]]
            solver_status.set_text(f"Solver: {label}")
            solver_status.classes(add=color)
            suffix = f" · Attempt {last['attempt']}" if last["attempt"] else ""
            solver_stage.set_text(last["stage"] + suffix)
            solver_message.set_text(message)
        else:
            solver_status.set_text("Solver: —")
            solver_stage.set_text("")
            solver_message.set_text("No solver outcome recorded.")
        outcome_rows.clear()
        with outcome_rows:
            if not outcomes:
                ui.label("No solver outcome recorded.").classes("lab-muted")
            for outcome in outcomes:
                label, _, color = status_labels[outcome["status"]]
                if outcome["stage"].startswith("Refinement "):
                    label = ("Applied" if outcome["status"] in ("feasible", "optimal") else "Skipped") + f" · {label}"
                suffix = f" · Attempt {outcome['attempt']}" if outcome["attempt"] else ""
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    ui.label(outcome["stage"] + suffix)
                    with ui.row().classes("items-center gap-3"):
                        if outcome["duration_ms"] is not None:
                            ui.label(f"{outcome['duration_ms'] / 1000:.2f} s").classes("text-xs lab-muted")
                        ui.label(label).classes(f"font-medium {color}")

        target = diagnostic_target(item)
        analysis_panel.set_visibility(target is not None)
        open_analysis.set_visibility(target is not None)
        analyze_button.set_enabled(target is not None and not analyzing)
        analysis_seconds.set_enabled(not analyzing)
        analysis_result.clear()
        with analysis_result:
            document = item.get("infeasibility_analysis")
            if not document:
                ui.label("No analysis recorded.").classes("text-xs lab-muted")
                return
            result = document["result"]
            label, _, color = status_labels[result["status"]]
            ui.label(f"{document['stage']} · {label} · {result['wall_time_seconds']:.2f} s").classes(
                f"font-semibold {color}")
            ui.label(result["message"]).classes("text-sm whitespace-normal")
            conflicts = result["conflicting_constraints"]
            if result["status"] == "infeasible" and conflicts:
                ui.label(f"Conflicting groups ({len(conflicts)} of {len(result['assumed_constraints'])})").classes(
                    "font-semibold text-sm")
                for key in conflicts:
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("error_outline").classes("text-rose-300")
                        ui.label(key.replace("_", " ").capitalize())
            if result["always_enforced_constraints"]:
                ui.label("Additional always-enforced groups: " + ", ".join(
                    result["always_enforced_constraints"])).classes("text-xs lab-muted")
            json_panel("Analysis details", document)

    def render():
        item = state["record"]
        evaluation_active = workspace.active_view == "Evaluation"
        # Evaluation owns its inspector. Keep only case navigation for legacy
        # multi-case runs; management actions remain available in other tabs.
        show_case_controls = not evaluation_active or bool(item and len(item["cases"]) > 1)
        workspace.controls.set_visibility(show_case_controls)
        workspace.controls_divider.set_visibility(show_case_controls)
        for control in (status, sound_button, solver_status, solver_stage,
                        solver_message, terminate, retry_button):
            control.set_visibility(not evaluation_active)
        case_label.set_visibility(show_case_controls)
        case_picker.set_visibility(show_case_controls)
        if not item:
            return
        cases = item["cases"]
        snapshot = item["snapshot"]
        count = len(snapshot.get("maps", {"Generation": None}))
        status.set_text(f"Run: {item['status'].replace('_', ' ').capitalize()} · {len(cases)} / {count} cases")
        terminate.set_enabled(item["status"] in ("queued", "running", "termination_requested"))
        retry_button.set_enabled(
            item["status"] not in ("queued", "running", "termination_requested")
            and snapshot.get("workflow_version") == 2
        )
        case_picker.options = {i: case["name"] for i, case in enumerate(cases)}
        if case_picker.value not in case_picker.options:
            case_picker.value = 0 if cases else None
        case_picker.update()
        case = cases[case_picker.value] if case_picker.value is not None else None
        render_solver_status(item, case)
        if evaluation_active:
            open_analysis.set_visibility(False)
        if case and case.get("opening_status") not in (None, "optimal", "feasible", "running"):
            status.set_text(status.text + " · Openings: " + case["opening_status"].replace("_", " "))
        if case and case.get("evaluation_status") in ("invalid", "error", "unavailable"):
            status.set_text(status.text + " · Evaluation: " + case["evaluation_status"])
        stages = case["stages"] if case else []
        stage_picker.options = {
            stage["name"]: stage["name"] + (
                " · Applied" if (stage["data"].get("result") or {}).get("floor_plan") else " · Skipped"
            ) if stage["name"].startswith("Refinement ") else stage["name"]
            for stage in stages
        }
        if stage_picker.value not in stage_picker.options:
            stage_picker.value = stages[0]["name"] if stages else None
        stage_selectable = workspace.active_view not in ("Post Process", "Openings", "Evaluation")
        stage_label.set_visibility(bool(stages) and stage_selectable)
        stage_picker.set_visibility(bool(stages) and stage_selectable)
        copy_button.set_visibility(workspace.active_view not in ("Post Process", "Evaluation"))
        stage_picker.update()
        selected_stage = OPENING_STAGE if workspace.active_view in ("Openings", "Evaluation") else stage_picker.value
        stage = next((entry for entry in stages if entry["name"] == selected_stage), None)
        state["case"], state["stage"] = case, stage
        data = stage["data"] if stage else {}
        plan = (data.get("result") or {}).get("floor_plan")
        copy_button.set_enabled(bool(plan))
        scoring = (case.get("scoring") or {}) if case else {}
        scoring_details = scoring.get("details") or {}
        document = (snapshot.get("input") or snapshot.get("maps", {}).get(case["name"])) if case else None
        if document and case.get("active_specification") and (
            workspace.active_view in ("Post Process", "Openings", "Evaluation")
            or (stage and stage["name"] in ("Post-process", OPENING_STAGE))
        ):
            document = {**document, "specification": case["active_specification"]}
        if workspace.active_view == "Post Process":
            repair_view.update(case, document)
        elif workspace.active_view == "Openings":
            opening_view.update(case, document, snapshot.get("configuration") or {})
        elif workspace.active_view == "Evaluation":
            evaluation_view.update(case, document)
        canvas_title.set_text(stage["name"] if stage else "Floor plan")
        coverage = snapshot.get("coverage")
        selection = snapshot.get("hallway_selection") or {}
        if plan:
            hall_label = str(sum(room["room_type"] == "hallway" for room in plan["rooms"]))
        elif selection.get("mode") == "solver":
            hall_label = f"{selection['minimum']}–{selection['maximum']}"
        else:
            hall_label = str(coverage["hallway_count"]) if coverage else ""
        canvas_meta.set_text(
            f"{hall_label} hallways · Minimum coverage {coverage['minimum_ratio']:.1%}"
            if coverage else (case["name"] if case else "")
        )
        is_post = bool(plan and stage and stage["name"] == "Post-process"
                       and any(row.get("evaluator_key") == "inward_recess"
                               for row in scoring_details.get("evaluator_results", [])))
        recess_toggle.set_visibility(is_post)
        canvas.show_plan(
            plan,
            document,
            case["name"] if case else None,
            scoring_details if is_post else {},
            message=("Refinement skipped; continuing with the last successful layout"
                     if stage and stage["name"].startswith("Refinement ") and not plan
                     else "No floor plan available for this stage" if case else "Waiting for a case"),
        )
        details.clear()
        with details:
            if case:
                if case["status"] == "running" and case.get("current_attempt"):
                    ui.label(f"Generation attempt {case['current_attempt']}")
                score = ((case.get("scoring") or {}).get("result") or {}).get("total_score")
                score_text = ("Invalid" if scoring.get("result", {}).get("passed_critical") is False
                              else f"{score:.2f}" if isinstance(score, (float, int)) else "—")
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
        diagnostics.clear()
        with diagnostics:
            json_panel("Run snapshot", item["snapshot"])
            if case:
                json_panel("Case and stage diagnostics", case)

    async def refresh():
        try:

            item = await run.io_bound(runtime.store.read_run, experiment_id)
            if item != state["record"]:
                previous_status = state["record"]["status"] if state["record"] else None
                state["record"] = item
                render()
                sound = _completion_sound(previous_status, item["status"])
                if sound and state["sound_enabled"]:
                    notes = [880, 1174, 1568] if sound == "success" else [440, 330, 220]
                    ui.run_javascript(
                        """(async () => {
                          const ctx = window.__ma1AudioContext;
                          if (!ctx || ctx.state !== 'running') return;
                          [NOTES].forEach((frequency, index) => {
                            const start = ctx.currentTime + index * 0.31;
                            const oscillator = ctx.createOscillator();
                            const gain = ctx.createGain();
                            oscillator.type = 'sine';
                            oscillator.frequency.value = frequency;
                            gain.gain.setValueAtTime(0.0001, start);
                            gain.gain.exponentialRampToValueAtTime(0.7, start + 0.025);
                            gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.27);
                            oscillator.connect(gain);
                            gain.connect(ctx.destination);
                            oscillator.start(start);
                            oscillator.stop(start + 0.28);
                          });
                        })()""".replace("[NOTES]", json.dumps(notes))
                    )
            if item["status"] not in ("queued", "running", "termination_requested"):
                timer.deactivate()
        except Exception as exc:
            timer.deactivate()
            notify_error(exc)

    def toggle_sound():
        state["sound_enabled"] = not state["sound_enabled"]
        sound_button.set_text(f"Sound alerts: {'on' if state['sound_enabled'] else 'off'}")

    async def stop():
        try:
            await run.io_bound(runtime.store.request_stop, experiment_id)
            timer.activate()
        except Exception as exc:
            notify_error(exc)

    async def rerun():
        try:
            new_run_id = await run.io_bound(retry, runtime, experiment_id)
            ui.navigate.to(f"/experiments/p03a/runs/{new_run_id}")
        except Exception as exc:
            notify_error(exc)

    async def diagnose():
        nonlocal analyzing
        if analyzing or diagnostic_target(state["record"]) is None:
            return
        seconds = analysis_seconds.value
        if seconds is None:
            analysis_progress.set_text("Enter a positive time limit.")
            return
        analyzing = True
        analyze_button.disable()
        analysis_seconds.disable()
        analysis_progress.set_text("Queued or analyzing…")
        try:
            # Use the experiment's existing single-worker queue, not a parallel
            # solver running alongside normal generation.
            future = runtime.submit(analyze_run, runtime, experiment_id, seconds)
            await asyncio.wrap_future(future)
            analysis_progress.set_text("")
            await refresh()
        except Exception as exc:
            analysis_progress.set_text(str(exc))
        finally:
            analyzing = False
            analyze_button.set_enabled(diagnostic_target(state["record"]) is not None)
            analysis_seconds.enable()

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
    sound_button.on(
        "click", toggle_sound,
        js_handler="(...args) => { const enabled = sessionStorage.getItem('ma1.sound_alerts') !== 'true'; "
                    "sessionStorage.setItem('ma1.sound_alerts', String(enabled)); "
                    "if (enabled) { window.__ma1AudioContext = window.__ma1AudioContext || new AudioContext(); "
                    "window.__ma1AudioContext.resume().catch(() => {}); } emit(...args); }",
    )
    retry_button.on_click(rerun)
    copy_button.on_click(copy_floor_plan)
    open_analysis.on_click(lambda: workspace.select_view("Diagnostics"))
    analyze_button.on_click(diagnose)
    await ui.context.client.connected()
    state["sound_enabled"] = await ui.run_javascript(
        "sessionStorage.getItem('ma1.sound_alerts') === 'true'"
    )
    sound_button.set_text(f"Sound alerts: {'on' if state['sound_enabled'] else 'off'}")
    if state["sound_enabled"]:
        ui.run_javascript(
            "(async () => { window.__ma1AudioContext = window.__ma1AudioContext || new AudioContext(); "
            "await window.__ma1AudioContext.resume().catch(() => {}); })()"
        )
    timer = ui.timer(1, refresh, immediate=False)
    await refresh()
