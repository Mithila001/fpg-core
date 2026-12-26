"""Inspect completed architectural evaluation without recomputing any scores."""
from nicegui import ui

from experiments.p_series.plan_view import ResultCanvas
from fpg_lab.ui.components import action_button, json_panel

from .openings import OPENING_STAGE

EVALUATORS = {
    "geometry_integrity": "Geometry Integrity",
    "enclosed_voids": "Enclosed Voids",
    "inward_recess": "Inward Recess",
    "exterior_exposure_compliance": "Exterior Exposure Compliance",
    "exterior_shape_quality": "Exterior Shape Quality",
    "room_size_quality": "Room Size Quality",
    "architectural_room_relationship_quality": "Room Relationship Quality",
    "architectural_floor_traffic_quality": "Floor Traffic Quality",
    "private_zone_quality": "Private Zone Quality",
    "living_space_quality": "Space Allocation Quality",
    "room_placement_quality": "Room Placement Quality",
    "natural_ventilation": "Natural Ventilation",
}
COMPLIANCE = "exterior_exposure_compliance"
PLACEMENT = "room_placement_quality"
CRITICAL_KEYS = {"geometry_integrity", "enclosed_voids", "inward_recess", COMPLIANCE}
TRAFFIC = "architectural_floor_traffic_quality"
PRIVACY = "private_zone_quality"
VENTILATION = "natural_ventilation"
EXTERIOR = "exterior_shape_quality"
ROUTE_COLORS = ("#79d7a6", "#8cb9ff", "#f1cf76", "#c7a5fb", "#71cbd3", "#e6a2c4")
RECESS_VIOLATIONS = {
    "INWARD_RECESS_WIDTH_BELOW_MINIMUM": "width below minimum",
    "INWARD_RECESS_DEPTH_TO_WIDTH_EXCEEDED": "depth-to-width ratio exceeded",
    "INWARD_RECESS_TOO_MANY_LEVELS": "nesting limit exceeded",
    "INWARD_RECESS_TOO_MANY_BRANCHES": "branch limit exceeded",
}


def evaluation_rows(case):
    scoring = (case or {}).get("scoring") or {}
    result = scoring.get("result") or {}
    rows = {row["evaluator_key"]: row for row in result.get("evaluator_results", [])}
    for detail in (scoring.get("details") or {}).get("evaluator_results", []):
        rows[detail["evaluator_key"]] = {**rows.get(detail["evaluator_key"], {}), **detail}
    for diagnostic in (case or {}).get("evaluation_diagnostics", []):
        key = diagnostic["evaluator_key"]
        if key not in rows or rows[key].get("status") == "skipped":
            if diagnostic.get("evaluation"):
                rows[key] = {**diagnostic["evaluation"], "diagnostic": True}
            else:
                rows[key] = {**rows.get(key, {}), "status": diagnostic["status"],
                             "diagnostic": True, "error": diagnostic.get("error")}
    return rows


def score_label(row):
    if row.get("status") != "completed":
        return row.get("status", "not run").replace("_", " ").capitalize()
    if row.get("passed_threshold") is not None:
        return "Pass" if row["passed_threshold"] else "Fail"
    value = row.get("raw_score")
    return f"{value:.1f}" if isinstance(value, (int, float)) else "—"


def ventilation_room_scores(payload):
    if payload.get("status") != "completed":
        return {}
    return {
        room["room_id"]: room["score"]
        for room in payload.get("rooms", [])
        if room.get("eligible") and isinstance(room.get("score"), (int, float))
    }


def route_rows(payload):
    if "routes" in payload:
        return payload["routes"]
    return [dict(route, rule_id=rule["rule"]["rule_id"])
            for rule in payload.get("rules", []) for route in rule.get("routes", [])]


def evaluation_overlays(key, payload, routes=(), selected_route="all", selected_check=None):
    overlays = []

    def append(ring, color, label, detail, **style):
        if ring:
            overlays.append({"ring": ring, "color": color, "label": label,
                             "detail": detail, "dashed": False, **style})

    if key == "enclosed_voids":
        for i, void in enumerate(payload.get("voids", []), 1):
            append(void["points"], "#f38ba8" if void["affects_score"] else "#dcdcaa",
                   f"Void {i}", f"Area {void['area'] / 100:.2f} m²", fill_alpha="65")
    elif key == EXTERIOR:
        for i, recess in enumerate(payload.get("recesses", []), 1):
            color = "#f38ba8" if recess["severity"] > 0 else "#dcdcaa"
            detail = (f"Width {recess['width'] / 10:.2f} m · depth {recess['depth'] / 10:.2f} m"
                      f" · ratio {recess['ratio']:.2f} · severity {recess['severity']:.2f}")
            for ring in recess["rings"]:
                append(ring, color, f"Recess {i}", detail, fill_alpha="42")
            append(recess["entrance"], color, f"Recess {i} entrance", detail,
                   closed=False, line_width=2, dashed=True)
        for i, cluster in enumerate(payload.get("clusters", []), 1):
            detail = f"{cluster['step_count']} nearby steps · excess {cluster['excess']}"
            for ring in cluster["steps"]:
                append(ring, "#f38ba8", f"Exterior cluster {i}", detail, closed=False, line_width=3)
            for ring in cluster["short_walls"]:
                append(ring, "#f5b971", f"Short wall · cluster {i}", detail,
                       closed=False, line_width=3)
    elif key == "inward_recess":
        for i, recess in enumerate(payload.get("recesses") or (), 1):
            region = recess.get("region") or {}
            sections = recess.get("sections") or ()
            codes = set(region.get("violation_codes") or ())
            for section in sections:
                codes.update(section.get("violation_codes") or ())
            color = "#f38ba8" if codes else "#79d7a6"
            reasons = ", ".join(
                RECESS_VIOLATIONS.get(code, code.replace("_", " ").lower())
                for code in sorted(codes)
            )

            def measurement(shape):
                return (f"Width {shape.get('width', 0) / 10:.2f} m Â· "
                        f"depth {shape.get('depth', 0) / 10:.2f} m Â· "
                        f"area {shape.get('area', 0) / 100:.2f} mÂ² Â· "
                        f"ratio {shape.get('depth_to_width_ratio', 0):.2f} Â· "
                        f"level {shape.get('level', 0)}")

            detail = measurement(region) + f" Â· {recess.get('branch_count', 0)} branches"
            if reasons:
                detail += f" Â· {reasons}"
            for polygon in region.get("polygons") or ():
                if polygon:
                    append(polygon[0], color, f"Inward recess {i}", detail, fill_alpha="32")
            append(recess.get("entrance"), color, f"Inward recess {i} entrance", detail,
                   closed=False, line_width=2.5, dashed=True)
            for section_index, section in enumerate(sections, 1):
                section_codes = section.get("violation_codes") or ()
                section_color = "#f38ba8" if section_codes else "#79d7a6"
                section_detail = measurement(section)
                if section_codes:
                    section_detail += " Â· " + ", ".join(
                        RECESS_VIOLATIONS.get(code, code.replace("_", " ").lower())
                        for code in sorted(section_codes)
                    )
                for polygon in section.get("polygons") or ():
                    if polygon:
                        append(polygon[0], section_color,
                               f"Recess {i} section {section_index}", section_detail,
                               fill_alpha="58", line_width=2.5)
                for entrance_index, entrance in enumerate(section.get("entrances") or (), 1):
                    append(entrance, section_color,
                           f"Recess {i} section {section_index} entrance {entrance_index}",
                           section_detail, closed=False, line_width=2, dashed=True)
    elif key in (COMPLIANCE, PLACEMENT):
        for check in payload.get("checks", []):
            if selected_check is not None and check["id"] != selected_check:
                continue
            append(check.get("reference_line"), "#91b8e5", check["label"],
                   "Preferred position threshold", closed=False, dashed=True, line_width=2)
            for room in check["rooms"]:
                if key == COMPLIANCE:
                    failed = not room["passed"] and check["passed"] is False
                    color = "#f38ba8" if failed else "#79d7a6" if room["passed"] else "#f1cf76"
                    detail = f"{room['name']} · {_check_measurement(room)}"
                    if failed or not room["segments"]:
                        append(room["ring"], color, check["label"], detail, fill_alpha="32")
                else:
                    color = "#79d7a6" if room["score"] >= 100 - 1e-6 else "#f1cf76"
                    detail = f"{room['name']} · {_check_measurement(room)} · {room['score']:.1f}/100"
                    append(room["ring"], color, check["label"], detail, fill_alpha="30")
                for segment in room["segments"]:
                    append(segment["points"], color, f"{room['name']} · {segment['side']}",
                           f"{detail} · exposed segment {segment['length']/10:.2f} m",
                           closed=False, line_width=4)
    elif key == TRAFFIC and selected_check == "hallway_utilization":
        for room in (payload.get("hallway_utilization") or {}).get("rooms", []):
            color = "#79d7a6" if room["used"] else "#f38ba8"
            append(room["ring"], color, room["name"],
                   f"{room['area']/100:.1f} m² · Traffic trips {room['traffic_trip_count']} · Privacy trips {room['privacy_trip_count']}",
                   fill_alpha="42")
    elif key in (TRAFFIC, PRIVACY):
        for i, route in enumerate(routes):
            if selected_route not in ("all", str(i)) or route.get("distance") is None:
                continue
            if key == PRIVACY:
                color = "#79d7a6" if route["score"] == 100 else "#f1cf76" if route["score"] > 0 else "#f38ba8"
                detail = f"Walk {route['distance'] / 10:.2f} m · privacy {route['score']:.1f} · penalty {route['penalty']:.1f}"
                charged = [room["room_name"] for room in route.get("intermediate_rooms", [])
                           if room["penalty"] > 0]
                if charged:
                    detail += " · via " + ", ".join(charged)
            else:
                color = "#f38ba8" if route.get("private_transit_ids") else ROUTE_COLORS[i % len(ROUTE_COLORS)]
                detail = f"Walk {route['distance'] / 10:.2f} m · score {route['score']:.1f}"
            append(route.get("points"), color,
                   f"{route['source_id']} → {route['destination_id']}", detail,
                   closed=False, line_width=2.5, endpoints=True,
                   world_width=2 * payload.get("clearance", 3))
    return overlays


def _check_measurement(room):
    if room["unit"] == "ratio":
        return f"{room['actual']:.0%} / {room['target']:.0%}"
    return f"{room['actual']/10:.2f} m / {room['target']/10:.2f} m"


def _check_score(check):
    if "passed" in check:
        return "N/A" if check["passed"] is None else "Pass" if check["passed"] else "Fail"
    score = check.get("score")
    return "N/A" if score is None else f"{score:.1f}"


def _metric_value(metric):
    value = metric["value"]
    unit = metric.get("unit")
    if unit == "square_units":
        return f"{value / 100:.2f} m²"
    if unit in ("units", "project_units"):
        return f"{value / 10:.2f} m"
    return f"{value:.3g}" + (f" {unit}" if unit else "")


def _item(label, value, *, color=""):
    with ui.row().classes("w-full justify-between items-start gap-2 flex-nowrap"):
        ui.label(label).classes("text-xs lab-muted min-w-0 break-words")
        ui.label(str(value)).classes("text-xs font-medium tabular-nums text-right " + color)


class EvaluationView:
    def __init__(self, workspace):
        self.case = None
        self.document = None
        self.plan = None
        self.rows = {}
        self.names = {}
        self.updating = False
        self.openings_visible = True
        self.selected_key = EXTERIOR
        with workspace.main("Evaluation").classes("ma1-result-pane"):
            with ui.row().classes("w-full items-center justify-between gap-2"):
                with ui.column().classes("gap-0 min-w-0"):
                    self.title = ui.label("Final floor plan evaluation").classes("text-base font-semibold")
                    self.caption = ui.label().classes("text-xs lab-muted")
                with ui.row().classes("items-center gap-1"):
                    self.mode = ui.toggle(["Paths", "Heatmap", "Coverage"], value="Paths").props("dense no-caps")
                    self.mode.set_visibility(False)
                    self.openings_button = action_button(
                        "Openings", icon="visibility", role="subtle", on_click=self.toggle_openings
                    ).props('dense no-caps aria-pressed="true"').classes(
                        "ma1-evaluation-opening-toggle"
                    ).tooltip("Show or hide doors, windows and passages")
                    for icon, action, label in (
                        ("remove", "out", "Zoom out"), ("add", "in", "Zoom in"),
                        ("fit_screen", "fit", "Fit floor"),
                    ):
                        action_button(icon=icon, role="subtle", on_click=lambda action=action: self.canvas.camera(action)).props(
                            f'dense aria-label="{label}"').tooltip(label)
            self.canvas = ResultCanvas()
            self.legend = ui.label("Hover to inspect · Wheel to zoom · Drag to pan").classes("text-xs lab-muted")
        with workspace.context("Evaluation").classes("ma1-evaluation-context"):
            self.summary = ui.column().classes("w-full gap-1")
            ui.separator()
            with ui.column().classes("w-full gap-1") as self.critical_section:
                ui.label("Critical validation").classes("text-sm font-semibold")
                self.critical_selector = ui.radio(
                    {k: v for k, v in EVALUATORS.items() if k in CRITICAL_KEYS}, value=None
                ).props("dense").classes("w-full ma1-evaluation-selector")
            ui.separator()
            with ui.column().classes("w-full gap-1") as self.functional_section:
                ui.label("Functional quality").classes("text-sm font-semibold")
                self.functional_selector = ui.radio(
                    {k: v for k, v in EVALUATORS.items() if k not in CRITICAL_KEYS}, value=EXTERIOR
                ).props("dense").classes("w-full ma1-evaluation-selector")
            self.rule_picker = ui.select({}, label="Check").props("dense outlined").classes("w-full")
            self.rule_picker.set_visibility(False)
            self.route_picker = ui.select({"all": "All routes"}, value="all", label="Walking route").props(
                "dense outlined").classes("w-full")
            self.route_picker.set_visibility(False)
            ui.separator()
            self.inspector = ui.column().classes("w-full gap-2")
        self.critical_selector.on_value_change(lambda e: self.select_evaluator(e.value))
        self.functional_selector.on_value_change(lambda e: self.select_evaluator(e.value))
        self.rule_picker.on_value_change(lambda _: self.render_selected())
        self.mode.on_value_change(lambda _: self.render_selected())
        self.route_picker.on_value_change(lambda _: self.render_selected())

    def select_evaluator(self, key):
        if self.updating or key is None:
            return
        self.selected_key = key
        self.updating = True
        try:
            self.critical_selector.value = key if key in self.critical_selector.options else None
            self.functional_selector.value = key if key in self.functional_selector.options else None
            self.rule_picker.value = None
            self.route_picker.value = "all"
        finally:
            self.updating = False
        self.render_selected()

    def toggle_openings(self):
        self.openings_visible = not self.openings_visible
        icon = "visibility" if self.openings_visible else "visibility_off"
        self.openings_button.set_text("Openings" if self.openings_visible else "Openings off")
        self.openings_button.props(f'icon={icon} aria-pressed="{str(self.openings_visible).lower()}"')
        self.canvas.set_layer("openings", self.openings_visible)

    def update(self, case, document):
        self.updating = True
        try:
            self.case, self.document = case, document
            case = case or {}
            opening = next((stage for stage in case.get("stages", []) if stage["name"] == OPENING_STAGE), None)
            self.plan = ((opening or {}).get("data", {}).get("result") or {}).get("floor_plan")
            self.openings_button.set_enabled(bool(self.plan and self.plan.get("openings")))
            self.rows = evaluation_rows(case) if self.plan and case.get("scoring_basis") == "openings" else {}
            self.names = {r["id"]: r.get("name", r["id"]) for r in (self.plan or {}).get("rooms", [])}
            keys = EVALUATORS if not self.rows else {
                **{k: label for k, label in EVALUATORS.items() if k in self.rows},
                **{k: k.replace("_", " ").title() for k in self.rows if k not in EVALUATORS},
            }
            critical = {key for key in keys if self.rows.get(key, {}).get("group_key") == "critical"
                        or key in CRITICAL_KEYS}
            if self.selected_key not in keys:
                self.selected_key = next(iter(keys))
            for selector, section, group_keys in (
                (self.critical_selector, self.critical_section, critical),
                (self.functional_selector, self.functional_section, set(keys) - critical),
            ):
                selector.options = {key: f"{label} · {score_label(self.rows.get(key, {}))}"
                                    for key, label in keys.items() if key in group_keys}
                section.set_visibility(bool(selector.options))
                selector.value = self.selected_key if self.selected_key in selector.options else None
                selector.update()
            self.summary.clear()
            with self.summary:
                result = (case.get("scoring") or {}).get("result") or {}
                status = case.get("evaluation_status")
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    ui.label("Architectural quality" if EXTERIOR in self.rows or not self.rows
                             else "Legacy quality score").classes("text-sm font-medium lab-muted")
                    if case.get("evaluation_duration_ms") is not None:
                        ui.label(f"{case['evaluation_duration_ms'] / 1000:.2f} s").classes(
                            "text-xs lab-muted tabular-nums"
                        ).tooltip("Evaluation time")
                if self.rows and result.get("passed_critical") is False:
                    ui.label("Invalid floor plan").classes("text-lg font-semibold text-rose-300")
                    ui.label("Quality score withheld · independent diagnostics where available").classes("text-xs lab-muted")
                elif self.rows and isinstance(result.get("total_score"), (int, float)):
                    with ui.row().classes("items-baseline gap-2"):
                        ui.label(f"{result['total_score']:.1f}").classes("text-3xl font-semibold tabular-nums")
                        ui.label("/ 100").classes("text-sm lab-muted")
                else:
                    text = {"running": "Evaluating…", "error": "Evaluation error",
                            "unavailable": "Evaluation unavailable"}.get(status, "Waiting for openings")
                    ui.label(text).classes("text-base font-semibold")
                    if status == "unavailable":
                        ui.label("A completed opening layout is required.").classes("text-xs lab-muted")
                if status == "unavailable" and case.get("opening_error"):
                    ui.label(case["opening_error"]["message"]).classes("text-xs text-amber-300 whitespace-normal")
                if case.get("evaluation_error"):
                    ui.label(case["evaluation_error"]["message"]).classes("text-xs text-rose-300 whitespace-normal")
                if case.get("evaluation_diagnostic_error"):
                    ui.label("Some independent diagnostics failed: " + case["evaluation_diagnostic_error"]["message"]).classes("text-xs text-amber-300 whitespace-normal")
        finally:
            self.updating = False
        self.render_selected()

    def render_selected(self):
        if self.updating:
            return
        key = self.selected_key
        row = self.rows.get(key, {})
        payload = row.get("visualization_payload") or {}
        is_traffic = key == TRAFFIC
        is_privacy = key == PRIVACY
        routes = route_rows(payload) if is_traffic or is_privacy else []
        self.updating = True
        try:
            checks = payload.get("checks", []) if key in (COMPLIANCE, PLACEMENT) else []
            applicable = [c for c in checks if c["rooms"]]
            check_options = {c["id"]: f"{c['label']} · {_check_score(c)}" for c in applicable}
            self.rule_picker.options = check_options
            if self.rule_picker.value not in check_options:
                self.rule_picker.value = next((c["id"] for c in applicable if c.get("passed") is False),
                                              next(iter(check_options), None))
            self.rule_picker.update()
            self.rule_picker.set_visibility(bool(check_options))
            modes = ["Paths", "Heatmap", "Coverage"]
            if (payload.get("hallway_utilization") or {}).get("score") is not None:
                modes.append("Hallways")
            self.mode.options = modes
            if self.mode.value not in modes:
                self.mode.value = "Paths"
            self.mode.update()
            self.mode.set_visibility(is_traffic and bool(payload))
            self.route_picker.set_visibility(bool(payload) and (
                is_privacy or (is_traffic and self.mode.value == "Paths")
            ))
            options = {"all": "All routes", **{str(i): self._route_name(route) for i, route in enumerate(routes)}}
            self.route_picker.options = options
            if self.route_picker.value not in options:
                self.route_picker.value = "all"
            self.route_picker.update()
        finally:
            self.updating = False
        self.title.set_text(EVALUATORS.get(key, str(key).replace("_", " ").title()))
        self.caption.set_visibility(bool(row.get("diagnostic")))
        self.caption.set_text("Independent diagnostic · not counted in the score" if row.get("diagnostic") else "")
        selected_route = self.route_picker.value
        mode = self.mode.value
        if is_traffic and mode == "Hallways":
            overlays = evaluation_overlays(key, payload, selected_check="hallway_utilization")
        elif not is_traffic or mode == "Paths":
            overlays = evaluation_overlays(key, payload, routes, selected_route,
                                           self.rule_picker.value if key in (COMPLIANCE, PLACEMENT) else None)
        else:
            overlays = []
        heatmap = payload.get("heatmap") if is_traffic and mode == "Heatmap" else None
        coverage = {r["room_id"]: r for r in payload.get("rooms", [])} if is_traffic and mode == "Coverage" else None
        room_scores = ventilation_room_scores(payload) if key == VENTILATION else None
        self.canvas.show_evaluation(self.plan, self.document, (self.case or {}).get("name"),
                                    overlays=overlays, heatmap=heatmap, coverage=coverage,
                                    room_scores=room_scores,
                                    message="No completed opening layout available")
        legend = "Hover to inspect · Wheel to zoom · Drag to pan"
        if key == EXTERIOR:
            legend = "Yellow: acceptable recess · Pink: problematic recess / turns · Orange: short walls"
        elif key == "inward_recess":
            legend = "Green: passing recess / section · Pink: validation violation · Dashed: entrance"
        elif key == "enclosed_voids":
            legend = "Pink: enclosed void · Yellow: below area tolerance"
        elif key == COMPLIANCE:
            legend = "Green: qualifying exposure · Pink: failed check · Amber: nonqualifying alternative"
        elif key == PLACEMENT:
            legend = "Green: preferred placement · Amber: penalty · Blue dashed line: position threshold"
        elif key == VENTILATION:
            legend = "Red: low ventilation · Yellow: moderate · Green: high · Absolute score scale 0–100"
        elif is_traffic and mode == "Hallways":
            legend = "Green: used by traffic or privacy routes · Pink: unused hallway"
        elif is_privacy:
            legend = "Green: fully private · Amber: exposure penalty · Pink: zero privacy · Shaded band: walking clearance"
        elif is_traffic and mode == "Paths":
            legend = "Circle: start · Diamond: destination · Pink: private-room transit · Shaded band: walking clearance"
        elif is_traffic and mode == "Heatmap":
            maximum = max((c[2] for c in (heatmap or {}).get("cells", [])), default=0)
            legend = f"Yellow → red: increasing accumulated trip coverage · Peak {maximum:.1f} trips"
        elif is_traffic:
            legend = "Gray: <20% coverage · Blue: 20–50% · Amber: ≥50% · Pink: private-room transit"
        self.legend.set_text(legend)
        self.inspector.clear()
        with self.inspector:
            with ui.row().classes("w-full justify-between items-center gap-2 flex-nowrap"):
                ui.label(EVALUATORS.get(key, str(key).replace("_", " ").title())).classes(
                    "text-sm font-semibold min-w-0"
                )
                ui.label(score_label(row)).classes("text-lg font-semibold tabular-nums shrink-0")
            if not row:
                ui.label("No evaluation result for this view.").classes("text-xs lab-muted")
                return
            if row.get("diagnostic"):
                ui.label("Diagnostic only; not included in the final score.").classes("text-xs text-amber-300")
            if row.get("error"):
                ui.label(row["error"]).classes("text-xs text-rose-300")
            if row.get("status") != "completed":
                for finding in row.get("findings", []):
                    ui.label(finding["message"]).classes("text-xs lab-muted")
                return
            if row.get("passed_threshold") is None and not row.get("diagnostic"):
                _item("Contribution", f"{row.get('contribution', 0):.1f} points")
            if key == VENTILATION:
                _item("Configured functional weight", f"{row.get('configured_weight', 0):g}")
            findings = row.get("findings", [])
            if findings:
                with ui.expansion(f"Findings ({len(findings)})", value=True).props("dense").classes("w-full"):
                    for finding in findings:
                        ui.label(finding["message"]).classes("text-xs whitespace-normal " + (
                            "text-rose-300" if finding.get("severity") == "error" else "text-amber-300"
                            if finding.get("severity") == "warning" else "lab-muted"))
            if key == EXTERIOR:
                for label, score, _weight in payload.get("components", []):
                    _item(label, f"{score:.1f} / 100")
                if payload.get("recesses"):
                    with ui.expansion("Recess measurements", value=False).props("dense").classes("w-full"):
                        for i, recess in enumerate(payload["recesses"], 1):
                            _item(f"Recess {i}", f"{recess['width']/10:.1f} × {recess['depth']/10:.1f} m · ratio {recess['ratio']:.2f}")
            elif key == "inward_recess":
                settings = payload.get("settings") or {}
                if "minimum_width" in settings:
                    _item("Minimum recess width", f"{settings['minimum_width'] / 10:.2f} m")
                if "max_depth_to_width_ratio" in settings:
                    _item("Maximum depth-to-width ratio", f"{settings['max_depth_to_width_ratio']:.3g}")
                metrics = {metric["name"]: metric["value"] for metric in row.get("metrics", [])}
                if "recess_count" in metrics:
                    _item("Detected recesses", int(metrics["recess_count"]))
                if "violating_recess_count" in metrics:
                    _item("Violating recesses", int(metrics["violating_recess_count"]))
                recesses = payload.get("recesses") or ()
                if recesses:
                    with ui.expansion("Recess measurements", value=True).props("dense").classes("w-full"):
                        for i, recess in enumerate(recesses, 1):
                            region = recess.get("region") or {}
                            violated = bool(region.get("violation_codes")) or any(
                                section.get("violation_codes")
                                for section in recess.get("sections") or ()
                            )
                            _item(f"Recess {i}", "Violation" if violated else "Pass",
                                  color="text-rose-300" if violated else "text-green-300")
                            _item("Entrance width / depth",
                                  f"{region.get('width', 0) / 10:.2f} m / "
                                  f"{region.get('depth', 0) / 10:.2f} m")
                            _item("Recess area", f"{region.get('area', 0) / 100:.2f} mÂ²")
                            _item("Depth-to-width ratio",
                                  f"{region.get('depth_to_width_ratio', 0):.3g}")
                            _item("Nesting / branches",
                                  f"{region.get('level', 0)} / {recess.get('branch_count', 0)}")
                            for section_index, section in enumerate(recess.get("sections") or (), 1):
                                section_violated = bool(section.get("violation_codes"))
                                _item(
                                    f"Section {section_index}",
                                    f"{'Violation' if section_violated else 'Pass'} · "
                                    f"{section.get('width', 0) / 10:.2f} × "
                                    f"{section.get('depth', 0) / 10:.2f} m · "
                                    f"ratio {section.get('depth_to_width_ratio', 0):.3g} · "
                                    f"level {section.get('level', 0)}",
                                    color="text-rose-300" if section_violated else "text-green-300",
                                )
            elif key in (COMPLIANCE, PLACEMENT):
                for check in payload.get("checks", []):
                    label = check["label"]
                    score = _check_score(check)
                    with ui.expansion(f"{label} · {score}", value=check["id"] == self.rule_picker.value).props(
                        "dense"
                    ).classes("w-full"):
                        if not check["rooms"]:
                            ui.label("Not applicable").classes("text-xs lab-muted")
                        for room in check["rooms"]:
                            _item(room["name"], _check_measurement(room))
                            if key == COMPLIANCE:
                                result = "Meets requirement" if room["passed"] else "Does not meet requirement"
                                _item("Room check", result, color="text-green-300" if room["passed"] else
                                      "text-rose-300" if check["passed"] is False else "text-amber-300")
                            else:
                                _item("Room score", f"{room['score']:.1f}/100")
            elif key == "living_space_quality":
                for label, score, weight in payload.get("components", []):
                    if weight > 0:
                        _item(label, f"{score:.1f}/100")
                balance = payload.get("hallway_balance")
                if balance:
                    _item("Total hallway area", f"{balance['hallway_area']/100:.2f} m²")
                    _item("Total living area", f"{balance['living_area']/100:.2f} m²")
                    _item("Hallway / living", f"{balance['ratio']:.1%}")
                    _item("Preferred maximum", f"{balance['preferred_ratio']:.0%}")
                    _item("Zero-score ratio", f"{balance['zero_score_ratio']:.0%}")
            elif key == "room_size_quality":
                with ui.expansion("Room area compliance", value=True).props("dense").classes("w-full"):
                    for area in payload.get("areas", []):
                        _item(area["name"], f"{area['area']/100:.1f} m² · {area['score']:.0f}/100",
                              color="text-amber-300" if area["score"] < 100 else "")
                with ui.expansion("Relative size rules", value=False).props("dense").classes("w-full"):
                    for rule in payload.get("rules", []):
                        setting = rule["rule"]
                        label = (f"{setting['compared_type']} / {setting['reference_type']}"
                                 if "compared_type" in setting else f"{setting['room_type']} spread")
                        _item(label.replace("_", " "), f"{rule['actual']:.2f} · {rule['score']:.0f}/100")
            elif key == "architectural_room_relationship_quality":
                for rule in payload.get("rules", []):
                    _item(rule["rule"]["rule_id"].replace("_", " "), f"{rule['score']:.1f}/100")
                    for pair in rule.get("pairs", []):
                        _item(f"{self.names.get(pair['source_id'], pair['source_id'])} → {self.names.get(pair['target_id'], pair['target_id'])}",
                              f"{pair['distance']/10:.2f} m")
                    if "distance" in rule:
                        _item("Maximum separation", f"{rule['distance']/10:.2f} m")
            elif is_privacy:
                ui.label("Privacy-first routes · lowest cumulative penalty, then shortest distance").classes(
                    "text-xs lab-muted whitespace-normal"
                )
                with ui.expansion("Private trips", value=True).props("dense").classes("w-full"):
                    for i, route in enumerate(routes):
                        if selected_route not in ("all", str(i)):
                            continue
                        with ui.column().classes("w-full gap-1 py-1"):
                            _item(self._route_name(route), f"{route['score']:.0f}/100",
                                  color="text-green-300" if route["score"] == 100 else
                                  "text-amber-300" if route["score"] > 0 else "text-rose-300")
                            if route.get("distance") is None:
                                ui.label(route.get("reason") or "Unreachable").classes("text-xs text-rose-300")
                                continue
                            _item("Walking distance", f"{route['distance']/10:.2f} m")
                            _item("Cumulative penalty", f"{route['penalty']:.1f} points")
                            for room in route.get("intermediate_rooms", []):
                                if room["penalty"] > 0:
                                    _item(room["room_name"], f"−{room['penalty']:.0f}",
                                          color="text-rose-300" if room["penalty"] == 100 else "text-amber-300")
                            if not route["penalty"]:
                                ui.label("No privacy penalty").classes("text-xs text-green-300")
            elif is_traffic:
                for label, score, weight in payload.get("components", []):
                    if weight > 0:
                        _item(label, f"{score:.1f}/100")
                utilization = payload.get("hallway_utilization") or {}
                if utilization.get("score") is not None:
                    with ui.expansion("Hallway utilization", value=mode == "Hallways").props("dense").classes("w-full"):
                        for hall in utilization["rooms"]:
                            _item(hall["name"], "Used" if hall["used"] else "Unused",
                                  color="text-green-300" if hall["used"] else "text-rose-300")
                            _item("Area / trips", f"{hall['area']/100:.2f} m² · "
                                  f"{hall['traffic_trip_count']} traffic / {hall['privacy_trip_count']} privacy")
                with ui.expansion("Walking routes", value=mode == "Paths").props("dense").classes("w-full"):
                    for i, route in enumerate(routes):
                        if selected_route != "all" and mode == "Paths" and selected_route != str(i):
                            continue
                        _item(self._route_name(route), f"{route['score']:.0f}/100")
                        if route.get("distance") is None:
                            ui.label(route.get("reason") or "Unreachable").classes("text-xs text-rose-300")
                        else:
                            ratio = route.get("detour_ratio")
                            ui.label(f"Walk {route['distance']/10:.2f} m · detour {ratio:.2f}×" if ratio is not None
                                     else f"Walk {route['distance']/10:.2f} m").classes("text-xs lab-muted")
                            if route.get("private_transit_ids"):
                                ui.label("Via private room: " + ", ".join(self.names.get(i, i) for i in route["private_transit_ids"])).classes("text-xs text-rose-300")
                with ui.expansion("Room traffic coverage", value=mode == "Coverage").props("dense").classes("w-full"):
                    for room in payload.get("rooms", []):
                        _item(room["name"], f"{room['coverage_ratio']:.0%} covered")
                        if "mean_trip_coverage" in room:
                            _item("Mean trip coverage", f"{room['mean_trip_coverage']:.2f} trips")
                        if room["private_transit_ratio"]:
                            _item("Unrelated transit", f"{room['private_transit_ratio']:.1%}", color="text-rose-300")
            elif key == VENTILATION and payload.get("status") == "completed":
                analysis_rooms = {
                    room["room_id"]: room for room in (payload.get("analysis") or {}).get("rooms", [])
                }
                with ui.expansion("Room ventilation", value=True).props("dense").classes("w-full"):
                    for room in payload.get("rooms", []):
                        if not room.get("eligible"):
                            continue
                        physical = analysis_rooms.get(room["room_id"], {})
                        summaries = dict(physical.get("metric_summaries", []))
                        ach = (summaries.get("age_based_ach") or {}).get("weighted_mean")
                        ui.label(self.names.get(room["room_id"], room["room_id"])).classes(
                            "text-xs font-medium"
                        )
                        _item("Room score", f"{room['score']:.1f}/100")
                        _item("Weighted average age-based ACH",
                              f"{ach:.2f}" if isinstance(ach, (int, float)) else "Unavailable")
                        _item("Target ACH", f"{room['target_age_based_ach']:.1f}")
                        _item("Reliability", f"{room['reliability_score']:.0f}%")
            with ui.expansion("Measurements", value=key in ("geometry_integrity", "enclosed_voids", "living_space_quality")).props("dense").classes("w-full"):
                for metric in row.get("metrics", []):
                    if key == "inward_recess" and metric["name"] in (
                        "recess_count", "violating_recess_count"
                    ):
                        continue
                    _item(metric["name"].replace("_", " ").replace(".", " · "), _metric_value(metric))
            # Do not duplicate the large heatmap in another browser widget.
            raw = {**row, "visualization_payload": {k: v for k, v in payload.items() if k != "heatmap"}} if is_traffic else row
            json_panel("Raw evaluation details", raw)

    def _route_name(self, route):
        return f"{self.names.get(route['source_id'], route['source_id'])} → {self.names.get(route['destination_id'], route['destination_id'])}"
