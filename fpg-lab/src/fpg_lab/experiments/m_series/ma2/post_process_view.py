"""M-A-2-local post-process inspection; all measurements come from the saved trace."""
from collections import Counter

from nicegui import ui

from fpg_lab.ui.components import action_button
from fpg_lab.experiments.m_series.plan_view import (FLEXIBILITY_COLORS, ResultCanvas, flexibility_label,
                     flexibility_level, format_area)


class PostProcessView:
    def __init__(self, workspace):
        self.case = None
        self.document = None
        with workspace.main("Post Process").classes("ma1-result-pane"):
            with ui.row().classes("w-full items-center justify-between"):
                self.title = ui.label("Post Process").classes("text-base font-semibold")
                with ui.row().classes("items-center gap-2"):
                    self.grid = ui.checkbox("Grid", value=True).props("dense")
                    for icon, action in (("remove", "out"), ("add", "in"), ("fit_screen", "fit")):
                        action_button(icon=icon, role="subtle",
                                      on_click=lambda action=action: self.canvas.camera(action)).props("dense")
            self.canvas = ResultCanvas()
            ui.label("Wheel to zoom · Drag to pan · Hover for details").classes("text-xs lab-muted")
        with workspace.context("Post Process"):
            self.phase = ui.toggle(["Before", "After"], value="Before").props("dense no-caps").classes("w-full")
            self.mode = ui.radio(["Room flexibility", "Targets & walls", "Candidates", "Applied repairs"],
                                 value="Targets & walls").props("dense").classes("w-full")
            self.info = ui.column().classes("w-full gap-1")
        self.phase.on_value_change(lambda _: self.render())
        self.mode.on_value_change(lambda _: self.render())
        self.grid.on_value_change(lambda event: self.canvas.set_layer("grid", event.value))

    def update(self, case, document):
        self.case, self.document = case, document
        self.render()

    def render(self):
        stages = (self.case or {}).get("stages", [])
        index = next((i for i, stage in enumerate(stages) if stage["name"] == "Post-process"), None)
        self.info.clear()
        if index is None or index == 0:
            self.canvas.show_repair(None, self.document, None, [], {})
            with self.info:
                ui.label("No completed post-process stage.").classes("text-sm lab-muted")
            return
        post = stages[index]["data"]
        before = next((stage["data"] for stage in reversed(stages[:index])
                       if (stage["data"].get("result") or {}).get("floor_plan")), {})
        outcome = next((entry.get("outcome") or {} for entry in (post.get("details") or {}).get("executions", [])
                        if entry["processor_id"] == "wall_extension"), {})
        diagnostics = outcome.get("diagnostics", [])
        phase = self.phase.value.lower()
        before_plan = (before.get("result") or {}).get("floor_plan") or {}
        after_plan = (post.get("result") or {}).get("floor_plan") or {}
        plan = before_plan if phase == "before" else after_plan
        if not plan:
            self.canvas.show_repair(None, self.document, None, [], {})
            return
        names = {r["id"]: r.get("name", r["id"])
                 for r in [*before_plan.get("rooms", []), *after_plan.get("rooms", [])]}
        overlays = []
        flexibility = {}
        rows = []
        mode = self.mode.value
        self.title.set_text(f"Post Process · {self.phase.value}")

        def overlay(geometry, color, label, detail, dashed=False):
            if geometry:
                overlays.append(dict(ring=geometry, color=color, label=label,
                                     detail=detail, dashed=dashed))

        redirects = after_plan.get("identity_redirects") or {}
        merged_ids = set(redirects) | set(redirects.values()) if phase == "after" else set()
        if mode == "Room flexibility":
            for entry in diagnostics:
                metrics = entry.get("metrics") or {}
                if (entry["kind"] == "room_flexibility" and metrics.get("phase") == phase
                        and entry["room_id"] not in merged_ids):
                    flexibility[entry["room_id"]] = metrics
        elif mode == "Targets & walls":
            kind = "problem" if phase == "before" else "remaining_problem"
            for i, entry in enumerate((e for e in diagnostics if e["kind"] == kind), 1):
                label = f"{i}. {entry['detail'].replace('_', ' ').title()}"
                metrics = entry.get("metrics") or {}
                detail = f"{metrics['area']:.1f} u²" if "area" in metrics else entry["detail"]
                required = metrics.get("required", True)
                label += " · Required" if required else " · Optional"
                overlay(entry.get("geometry"), "#f38ba8" if required else "#e5b567", label, detail)
                for ident, wall in entry.get("shared_walls", []):
                    overlay(wall, "#75beff", names.get(ident, ident), label, True)
                rows.append((label, ", ".join(names.get(ident, ident)
                                               for ident in entry.get("associated_room_ids", []))))
        else:
            kind = "candidate" if mode == "Candidates" else "accepted"
            selected = [e for e in diagnostics if e["kind"] == kind]
            if kind == "candidate":
                # Display completed directional transactions in commit order.
                if phase == "before":
                    selected = [e for e in selected if (e.get("metrics") or {}).get("iteration", 0) == 0]
                # Each valid directional transaction is committed immediately.
            seen = set()
            for entry in selected:
                ident = entry.get("room_id")
                metrics = entry.get("metrics") or {}
                key = (ident, tuple(entry.get("bounds") or ()))
                if key in seen:
                    continue
                seen.add(key)
                label = names.get(ident, ident or "Repair")
                score = metrics.get("score")
                detail = (f"Score {score:.3f} · Iteration {metrics.get('iteration', 0) + 1}"
                          if isinstance(score, (int, float)) else entry.get("detail", ""))
                overlay(entry.get("geometry"), "#75beff" if kind == "candidate" else "#57c78a", label, detail)
                for _, wall in entry.get("shared_walls", []):
                    overlay(wall, "#dcdcaa", label, "Expansion contact wall", True)
                wall_score = metrics.get("wall_score")
                if isinstance(wall_score, (float, int)):
                    detail += f" · Wall {wall_score*100:.0f}/100"
                local_score = metrics.get("expansion_flexibility")
                if isinstance(local_score, (float, int)):
                    detail += f" · Fit {local_score*100:.0f}/100"
                if metrics.get("full_wall_available"):
                    detail += " · FWA"
                if metrics.get("micro_repair"):
                    detail += " · Micro-repair"
                rows.append((label, detail))

        self.canvas.show_repair(plan, self.document, (self.case or {}).get("name"), overlays, flexibility,
                                show_flexibility=mode == "Room flexibility")
        with self.info:
            metrics = outcome.get("metrics") or {}
            count = str(metrics.get("candidates_evaluated", 0))
            if "candidate_budget" in metrics:
                count += f" / {metrics['candidate_budget']}"
            ui.label(f"Patch checks {count} · Modified {metrics.get('rooms_modified', 0)}").classes("text-sm")
            if "footprint_evaluations" in metrics:
                ui.label(f"Transactions {metrics['transactions_attempted']} · "
                         f"Footprint analyses {metrics['footprint_evaluations']}").classes("text-xs lab-muted")
            if "transaction_retries" in metrics:
                ui.label(f"Retries {metrics['transaction_retries']} · "
                         f"Unchanged failures skipped {metrics['failed_targets_skipped']} · "
                         f"Early pocket rejects {metrics['early_pocket_rejections']}").classes("text-xs lab-muted")
            if "repair_rounds" in metrics:
                ui.label(f"Rounds {metrics['repair_rounds']} · {metrics['round_candidate_budget']} evaluations per round max").classes("text-xs lab-muted")
            ui.label(str(metrics.get("termination", "No repair trace"))).classes("text-xs lab-muted")
            if "remaining_required" in metrics:
                ui.label(f"Remaining required: {metrics['remaining_required']} · "
                         f"Optional: {metrics['remaining_optional']}").classes("text-sm")
            elif "remaining_problems" in metrics:
                ui.label(f"Remaining problems: {metrics['remaining_problems']}").classes("text-sm")
            ui.separator()
            if mode == "Room flexibility":
                ui.label("Expansion flexibility").classes("text-sm font-semibold")
                ui.label("Higher scores mean more expansion capacity and room-type flexibility, not a probability of success.").classes("text-xs lab-muted")
                with ui.row().classes("w-full items-center gap-x-3 gap-y-1"):
                    for level in ("Low", "Moderate", "High", "Disabled", "At limit", "No data"):
                        with ui.row().classes("items-center gap-1 flex-nowrap"):
                            ui.element("span").style(
                                f"width:9px;height:9px;border-radius:2px;background:{FLEXIBILITY_COLORS[level]}"
                            )
                            ui.label(level).classes("text-xs")
                ui.label("Low: 0–24 · Moderate: 25–59 · High: 60–100").classes("text-xs lab-muted")
                if merged_ids:
                    ui.label("Merged hallway components are omitted from the after flexibility view.").classes("text-xs lab-muted")
                if not flexibility:
                    ui.label("No room flexibility data for this view.").classes("text-xs lab-muted")
                units = (self.document or {}).get("project_units_per_meter") or 10
                for ident, value in sorted(flexibility.items(), key=lambda pair: -pair[1].get("score", 0)):
                    with ui.row().classes("w-full items-baseline justify-between gap-1"):
                        ui.label(names.get(ident, ident)).classes("text-sm font-medium")
                        ui.label(flexibility_label(value)).classes("text-xs font-medium").style(
                            f"color:{FLEXIBILITY_COLORS[flexibility_level(value)]}"
                        )
                    area = format_area(value.get("area", 0), units)
                    if value.get("reason"):
                        ui.label(f"Area {area} · {value['reason'].capitalize()}").classes("text-xs lab-muted")
                    else:
                        allowance = format_area(value.get("area_headroom", 0), units)
                        ui.label(f"Area {area} · Remaining allowance {allowance}").classes("text-xs lab-muted")
                        if "type_flexibility" in value:
                            ui.label(f"Room-type preference {value['type_flexibility'] * 100:.0f}/100").classes("text-xs lab-muted")
                if flexibility:
                    ui.label("Available walls and hard constraints are checked separately.").classes("text-xs lab-muted")
            else:
                if mode == "Candidates":
                    ui.label("Validated directional transactions. Later repairs use the intermediate geometry.").classes("text-xs lab-muted")
                if not rows:
                    ui.label("No geometry recorded for this view.").classes("text-xs lab-muted")
                for label, detail in rows:
                    ui.label(label).classes("text-sm font-medium")
                    ui.label(detail).classes("text-xs lab-muted")
                if mode == "Candidates":
                    reasons = Counter(e.get("detail", "unknown") for e in diagnostics if e["kind"] == "rejected")
                    for reason, count in reasons.most_common(5):
                        ui.label(f"{reason}: {count}").classes("text-xs lab-muted")
