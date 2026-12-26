"""Trial-local modal editor for fresh-seed preferences."""
import json
from copy import deepcopy

from nicegui import ui

from fpg_lab.ui.components import action_button

from .config import validate_seeding, with_seeding_defaults


def seeding_editor(config_text):
    with ui.dialog() as dialog, ui.card().classes("w-[760px] !max-w-[95vw] gap-4") as card:
        pass

    def open_editor():
        try:
            config = with_seeding_defaults(json.loads(config_text.value))
            draft = deepcopy(config["seeding"])
            validate_seeding(draft)
            rules = config["preprocessing_profile"]["preprocessing"]["room_count_rules"]
            room_types = list(dict.fromkeys(
                [r["room_type"] for r in rules] + list(draft["valid_zones"])))
            if not room_types:
                raise ValueError("No room types available")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            ui.notify(f"Cannot open seeding settings: {exc}", type="negative")
            return

        size = draft["zone_count_per_axis"]
        cells = {}

        def selected_cells():
            return {tuple(v) for v in draft["valid_zones"].get(room_selector.value, [])}

        def refresh_grid():
            selected = selected_cells()
            for cell, button in cells.items():
                if cell in selected:
                    button.props(add="unelevated aria-pressed=true", remove="outline")
                else:
                    button.props(add="outline aria-pressed=false", remove="unelevated")
            selection_note.set_text(
                f"{len(selected)} of {size * size} preferred zones" if selected
                else "No zone preference (whole floor)")

        def toggle(cell):
            selected = selected_cells()
            if cell in selected:
                selected.remove(cell)
            else:
                selected.add(cell)
            draft["valid_zones"][room_selector.value] = [
                list(v) for v in sorted(selected, key=lambda p: (p[1], p[0]))]
            refresh_grid()

        def apply():
            draft["guided_percent"] = int(mix.value)
            validate_seeding(draft)
            config["seeding"] = draft
            config_text.set_value(json.dumps(config, indent=2))
            dialog.close()

        card.clear()
        with card:
            ui.label("Seeding configuration").classes("text-lg font-semibold")
            ui.label("Preferred zones for fresh candidates only. Evaluation zoning is unchanged.").classes("text-sm lab-muted")
            with ui.row().classes("w-full items-start gap-6 flex-wrap md:flex-nowrap"):
                with ui.column().classes("grow min-w-[220px] items-center gap-2"):
                    ui.label("BACK").classes("text-xs lab-muted tracking-wider")
                    with ui.element("div").classes("grid w-full max-w-[310px] gap-1").style(
                        f"grid-template-columns: repeat({size}, minmax(0, 1fr))"
                    ):
                        for j in range(size, 0, -1):
                            for i in range(1, size + 1):
                                cell = (i, j)
                                cells[cell] = ui.button(
                                    f"{i}, {j}", color="primary",
                                    on_click=lambda _, cell=cell: toggle(cell)
                                ).props("outline no-caps dense").classes("w-full aspect-square min-w-0")
                    ui.label("FRONT").classes("text-xs lab-muted tracking-wider")
                    selection_note = ui.label("").classes("text-xs lab-muted")
                with ui.column().classes("min-w-[190px] gap-2"):
                    ui.label("Room type").classes("text-sm font-semibold")
                    room_selector = ui.radio(
                        {k: k.replace("_", " ").title() for k in room_types},
                        value=room_types[0]
                    ).props("dense")
                    room_selector.on_value_change(lambda _: refresh_grid())
            refresh_grid()
            ui.separator()
            ui.label("Fresh seed mix").classes("text-sm font-semibold")
            with ui.row().classes("w-full justify-between items-center"):
                guided = ui.label("").classes("text-sm font-medium lab-accent")
                unrestricted = ui.label("").classes("text-sm lab-muted")

            def update_mix(value):
                guided.set_text(f"Zone-guided {int(value)}%")
                unrestricted.set_text(f"Unrestricted {100 - int(value)}%")

            mix = ui.slider(min=0, max=100, step=1, value=draft["guided_percent"]).classes("w-full")
            mix.on_value_change(lambda event: update_mix(event.value))
            update_mix(mix.value)
            ui.label("Applies to initial and subsequent fresh seeds, not elite mutations.").classes("text-xs lab-muted")
            with ui.row().classes("w-full justify-end gap-2"):
                action_button("Cancel", role="subtle", on_click=dialog.close)
                action_button("Apply", role="main", on_click=apply)
        dialog.open()

    action_button("Configure seeding", role="general", icon="grid_on",
                  on_click=open_editor).classes("w-full")
