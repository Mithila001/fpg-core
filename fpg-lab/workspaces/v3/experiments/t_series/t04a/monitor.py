"""Canvas-first live inspection and replay of persisted MCP experiments."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

from infrastructure.evaluation.aggregation import RULE_DOMAIN
from infrastructure.experiment_history import ExperimentHistory, quality_progression
from infrastructure.experiment_runtime import recording_root as shared_recording_root
from infrastructure.visualization import FloorPlanCanvas
from nicegui import ui

from fpg_lab.ui.components import action_button, shell

from .workspace_style import duration_text, experiment_launch_prompt, readable, score_text, status_class, workspace_style

MANAGER_ROUTE = "/experiments/t04a"
CATEGORY_LABELS = {
    "CI": "Circulation", "DM": "Room shape, sizing and utilization",
    "EX": "Exposure placement", "FP": "Footprint", "OP": "Openings", "RE": "Relationships",
}


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, readable(category))


def recording_root() -> Path:
    return shared_recording_root()


# Retain the former helper for any local callers.
PathFromEnv = recording_root


def mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def rows(value) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def official_score(item: dict):
    value = item.get("quality_score")
    return value if item.get("quality_score_available") and item.get("validity") == "valid" and finite_score(value) else None


def finite_score(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 100


def response_data(item: dict) -> dict:
    return mapping(mapping(item.get("response")).get("data"))


def recorded_evaluation(item: dict, evidence: dict) -> dict:
    projected = mapping(evidence_projection(evidence).get("evaluation"))
    return (projected or mapping(item.get("evaluation")) or
            mapping(response_data(item).get("evaluation")))


def evidence_projection(evidence: dict) -> dict:
    """Adapt the recorded EvaluationResult, retaining older projected records."""
    result = mapping(evidence.get("result"))
    if not result:
        return evidence
    return {
        "evaluation": {
            "foundational": result.get("foundational"),
            "critical": result.get("critical"),
            "functional": result.get("functional"),
            "acceptance_status": result.get("acceptance_status"),
            "critical_satisfaction": result.get("critical_satisfaction"),
            "critical_score_ceiling": result.get("critical_score_ceiling"),
            "raw_functional_score": result.get("raw_functional_score"),
            "final_score": result.get("final_score"),
        },
        "evaluator_version": mapping(result.get("provenance")).get("evaluator_version"),
        "mandatory": {"rules": result.get("rules")},
        "quality": {
            "status": result.get("quality_status"), "score": result.get("quality_score"),
            "domains": result.get("domain_scores"), "domain_weights": result.get("domain_weights"),
            "categories": {
                domain: {"score": score, "weight": weight,
                         "status": ("measured" if finite_score(score) else
                                    "disabled" if weight == 0 else "unavailable")}
                for domain, score in mapping(result.get("domain_scores")).items()
                for weight in [mapping(result.get("domain_weights")).get(domain)]
            },
            "coverage": result.get("coverage"), "rules": result.get("quality_rules"),
            "weights": mapping(result.get("measurements")).get("quality_contributions"),
        },
    }


def mandatory_groups(payload: dict, evidence: dict) -> tuple[list, list, list]:
    mandatory = mapping(evidence_projection(evidence).get("mandatory"))
    all_rules = rows(mandatory.get("rules"))
    if isinstance(mandatory.get("rules"), list):
        return ([r for r in all_rules if r.get("status") == "fail"],
                [r for r in all_rules if r.get("status") in {"blocked", "undetermined", "error"}], all_rules)
    compact = mapping(payload.get("mandatory"))
    return (rows(compact.get("violations")),
            rows(compact.get("blocked_or_undetermined", compact.get("blocked"))), [])


def quality_categories(payload: dict, evidence: dict) -> dict:
    """Merge current category results with known legacy evidence per domain."""
    evidence_quality = mapping(evidence_projection(evidence).get("quality"))
    payload_quality = mapping(payload.get("quality"))
    normalized = {}
    sources = (
        (mapping(payload_quality.get("domains")), mapping(payload_quality.get("domain_weights"))),
        (mapping(evidence_quality.get("domains")), mapping(evidence_quality.get("domain_weights"))),
        (mapping(evidence_quality.get("categories")), mapping(evidence_quality.get("domain_weights"))),
        (mapping(payload_quality.get("categories")), mapping(payload_quality.get("domain_weights"))),
    )
    for source, weights in sources:
        for domain, value in source.items():
            entry = value if isinstance(value, dict) else {"score": value}
            score = entry.get("score")
            weight = entry.get("weight", weights.get(domain))
            status = entry.get("status")
            if not finite_score(score) and (status is None or status == "unavailable") and weight == 0:
                status = "disabled"
            normalized[domain] = {
                "score": score if finite_score(score) else None,
                "status": status or ("measured" if finite_score(score) else "unavailable"),
                "weight": weight,
            }
    return normalized


def quality_domains(payload: dict, evidence: dict) -> dict:
    """Retain the score-map helper for existing local consumers."""
    return {domain: category["score"] for domain, category in quality_categories(payload, evidence).items()}


def _json(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)


def _code_document(value):
    text = _json(value)
    action_button("Copy JSON", role="subtle", icon="content_copy", on_click=lambda: ui.clipboard.write(text)).props("dense")
    ui.code(text, language="json").classes("w-full overflow-auto")


def _finding(finding: dict):
    ui.label(str(finding.get("message") or finding.get("reason") or finding.get("code") or "Finding")).classes("text-sm break-words")
    subjects = finding.get("subjects")
    if subjects:
        ui.label("Affected: " + (", ".join(map(str, subjects)) if isinstance(subjects, list) else str(subjects))).classes("t04-muted")
    actual, expected = finding.get("actual"), finding.get("expected")
    if actual is not None or expected is not None:
        units = str(finding.get("units") or "")
        ui.label(f"Actual: {actual if actual is not None else '—'}   ·   Expected: {expected if expected is not None else '—'} {units}").classes("t04-muted break-all")


def _rule(rule: dict, *, include_measurements=False, contribution=None):
    with ui.column().classes("t04-rule"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(str(rule.get("rule_id") or rule.get("code") or "Rule")).classes("font-semibold")
            status = str(rule.get("status") or "")
            score = rule.get("raw_score", rule.get("score"))
            ui.label(" · ".join(part for part in (readable(status) if status else "", score_text(score) if score is not None else "") if part)).classes("t04-muted")
        if rule.get("quality_points_lost") is not None:
            ui.label(f"Quality points lost: {score_text(rule['quality_points_lost'])}" +
                     (" (diagnostic only)" if rule.get("diagnostic_only") else "")).classes("t04-muted")
        if rule.get("reason"):
            ui.label(str(rule["reason"])).classes("t04-muted")
        if rule.get("applicability"):
            ui.label("Applicability: " + readable(rule["applicability"])).classes("t04-muted")
        if isinstance(contribution, dict):
            weight = contribution.get("effective_weight")
            points = contribution.get("contribution")
            configured = contribution.get("configured_weight")
            weights = []
            if isinstance(weight, (int, float)):
                weights.append(f"Effective weight: {weight:.2%}")
            if configured is not None:
                weights.append(f"Configured weight: {configured}")
            if points is not None:
                weights.append(f"Contribution: {score_text(points)} points")
            if weights:
                ui.label(" · ".join(weights)).classes("t04-muted")
        findings = rows(rule.get("findings"))
        for finding in findings or ([rule] if rule.get("message") else []):
            _finding(finding)
        if include_measurements and rule.get("measurements"):
            ui.code(_json(rule["measurements"]), language="json").classes("w-full max-h-40 overflow-auto")


def _dialog(title: str, subtitle: str, sections: dict):
    """Freeze a selected record at dialog open; polling never rebuilds an open dialog."""
    with ui.dialog() as dialog, ui.card().classes("t04-dialog"):
        with ui.row().classes("t04-dialog-head w-full items-center justify-between"):
            with ui.column().classes("gap-0"):
                ui.label(title).classes("text-lg font-semibold")
                ui.label(subtitle).classes("t04-muted")
            action_button(icon="close", role="subtle", on_click=dialog.close).props("dense").tooltip("Close")
        with ui.element("div").classes("t04-dialog-grid"):
            nav = ui.column().classes("t04-dialog-nav")
            body = ui.column().classes("t04-dialog-body")
        buttons = {}
        def select(name):
            for label, button in buttons.items():
                button.classes(add="t04-candidate-selected" if label == name else "", remove="" if label == name else "t04-candidate-selected")
            body.clear()
            with body:
                ui.label(name).classes("text-xl font-semibold")
                sections[name]()
        with nav:
            for name in sections:
                buttons[name] = action_button(name, role="subtle", on_click=lambda name=name: select(name)).props("dense").classes("w-full")
        select(next(iter(sections)))
    dialog.open()


def _evaluation_dialog(experiment_id: str, item: dict, evidence: dict):
    payload = response_data(item)
    quality = mapping(evidence_projection(evidence).get("quality"))
    categories = quality_categories(payload, evidence)
    violations, blocked, mandatory = mandatory_groups(payload, evidence)
    quality_rules = rows(quality.get("rules"))
    details = rows(payload.get("quality_deficiencies", payload.get("quality_issues")))
    selected_score = official_score(item)

    def summary():
        ui.label(f"Validity: {readable(item.get('validity') or item.get('outcome'))}").classes(status_class(item.get("validity", "")))
        ui.label(f"Official quality: {score_text(selected_score)} / 100").classes("t04-value")
        ui.label(f"Execution: {readable(payload.get('execution_status', item.get('outcome')))}").classes("t04-muted")
        evaluation = recorded_evaluation(item, evidence)
        if evaluation:
            for stage in ("foundational", "critical", "functional"):
                stage_result = mapping(evaluation.get(stage))
                if stage_result:
                    ui.label(f"{readable(stage)} stage: {readable(stage_result.get('status'))}" +
                             (f" — {stage_result['reason']}" if stage_result.get("reason") else "")).classes("t04-muted")
            acceptance = evaluation.get("acceptance_status") or item.get("acceptance_status") or "unavailable"
            ui.label(f"Architectural acceptance: {readable(acceptance)}").classes(status_class(acceptance))
            ui.label(f"Raw functional score: {score_text(evaluation.get('raw_functional_score'))} / 100").classes("t04-value")
            ui.label(f"Combined final score: {score_text(evaluation.get('final_score'))} / 100").classes("t04-value")
            ui.label(f"Evaluator version: {evidence_projection(evidence).get('evaluator_version') or 'unavailable'}").classes("t04-muted")
        elif item:
            ui.label(f"Architectural acceptance: {readable(item.get('acceptance_status') or 'unavailable')}").classes("t04-muted")
            ui.label(f"Raw functional score: {score_text(item.get('quality_score'))} / 100").classes("t04-value")
            ui.label(f"Combined final score: {score_text(item.get('final_score'))} / 100").classes("t04-value")
        if not evidence:
            ui.label("Detailed recorded evidence is unavailable. Showing recorded AI feedback only.").classes("t04-warn")
        if item.get("error") or item.get("parse_error"):
            ui.label(str(item.get("error") or item.get("parse_error"))).classes("t04-warn")
        for finding in details:
            _rule(finding)

    def mandatory_section():
        if mandatory:
            for status in ("fail", "blocked", "undetermined", "error", "pass", "not_applicable"):
                matching = [r for r in mandatory if r.get("status") == status]
                if matching:
                    ui.label(f"{readable(status)} ({len(matching)})").classes("font-semibold mt-2")
                    for rule in matching:
                        _rule(rule, include_measurements=True)
        else:
            for heading, group in (("Failed checks", violations), ("Blocked or undetermined", blocked)):
                ui.label(heading).classes("font-semibold")
                if not group:
                    ui.label("None recorded").classes("t04-muted")
                for rule in group:
                    _rule(rule)
            ui.label("Complete rule list unavailable.").classes("t04-muted")

    def domain_section(domain):
        category = categories.get(domain, {})
        score = category.get("score")
        weight = category.get("weight")
        measurement = (score_text(score) if score is not None else readable(category.get("status")))
        ui.label(f"Category score: {measurement}" + (f" · Weight: {weight}" if weight is not None else "")).classes("t04-value")
        matching = [r for r in quality_rules if RULE_DOMAIN.get(r.get("rule_id")) == domain]
        if not matching:
            matching = [r for r in details if RULE_DOMAIN.get(r.get("rule_id")) == domain]
        if not matching:
            ui.label("No rule-level evidence recorded for this domain.").classes("t04-muted")
        for rule in matching:
            _rule(rule, include_measurements=True, contribution=mapping(quality.get("weights")).get(rule.get("rule_id")))

    def technical():
        ui.label("Recorded response").classes("font-semibold")
        _code_document(item)
        ui.label("Detailed recorded evidence").classes("font-semibold")
        if evidence:
            _code_document(evidence)
        else:
            ui.label("Unavailable").classes("t04-muted")

    sections = {"Summary": summary, "Mandatory checks": mandatory_section}
    for domain in categories:
        sections[category_label(domain)] = lambda domain=domain: domain_section(domain)
    sections["Technical data"] = technical
    _dialog("Evaluation details", f"{experiment_id} / Candidate #{item.get('evaluation_sequence')}", sections)


async def monitor_view(experiment_id: str) -> None:
    shell(None)
    ui.dark_mode().enable()
    workspace_style()
    history = ExperimentHistory(recording_root())
    current: dict[str, Any] = {"record": None, "items": [], "sequence": None, "shown": None, "item": {}, "evidence": {},
               "candidate_signature": None, "feedback_signature": None, "chart_signature": None, "record_anchor": None, "anchor_time": None}
    with ui.column().classes("t04-root t04-monitor") as workspace:
        with ui.row().classes("t04-toolbar"):
            with ui.row().classes("items-center gap-2 no-wrap"):
                action_button(icon="arrow_back", role="subtle", on_click=lambda: ui.navigate.to(MANAGER_ROUTE)).props("dense").tooltip("Experiment manager")
                ui.label(experiment_id).classes("font-semibold max-w-48 truncate").tooltip(experiment_id)
                status = ui.label("Waiting for record").classes("t04-status")
                action_button("Copy prompt", role="subtle", on_click=lambda: ui.clipboard.write(
                    experiment_launch_prompt(experiment_id)
                )).props("dense")
            with ui.row().classes("items-center gap-1 no-wrap"):
                previous = action_button(icon="chevron_left", role="subtle").props("dense").tooltip("Previous candidate")
                position = ui.label("— / —").classes("text-sm tabular-nums px-1")
                following = action_button(icon="chevron_right", role="subtle").props("dense").tooltip("Next candidate")
                latest = action_button("Latest", role="subtle").props("dense")
                best_button = action_button("Best", role="general").props("dense outline")
                follow = ui.switch("Follow latest", value=True).props("dense").classes("text-xs")
            with ui.row().classes("items-center gap-1"):
                with action_button(icon="more_horiz", role="subtle").props("dense").tooltip("Experiment information"):
                    with ui.menu():
                        ui.menu_item("Experiment configuration", on_click=lambda: open_configuration())
                        ui.menu_item("Activity log", on_click=lambda: open_activity())
        with ui.element("div").classes("t04-grid"):
            with ui.element("div").classes("t04-canvas-area"):
                canvas = FloorPlanCanvas()
                with ui.column().classes("t04-canvas-actions"):
                    action_button(icon="add", role="subtle", on_click=lambda: canvas.camera("in")).props("dense").tooltip("Zoom in")
                    action_button(icon="remove", role="subtle", on_click=lambda: canvas.camera("out")).props("dense").tooltip("Zoom out")
                    action_button(icon="fit_screen", role="subtle", on_click=lambda: canvas.camera("fit")).props("dense").tooltip("Fit plan")
            with ui.element("div").classes("t04-side"):
                with ui.tabs().classes("w-full").props("dense active-color=primary indicator-color=primary align=justify") as tabs:
                    overview_tab = ui.tab("Overview")
                    candidate_tab = ui.tab("Candidates")
                    evaluation_tab = ui.tab("Evaluation")
                with ui.tab_panels(tabs, value=evaluation_tab).classes("w-full").props("keep-alive"):
                    with ui.tab_panel(overview_tab):
                        with ui.element("div").classes("t04-metrics"):
                            metrics = {}
                            for name in ("Best candidate final score", "Elapsed time", "Evaluations", "Valid candidates"):
                                with ui.column().classes("gap-1"):
                                    ui.label(name).classes("t04-muted")
                                    value = ui.label("—").classes("t04-value")
                                    sub = ui.label("").classes("t04-muted")
                                    metrics[name] = value, sub
                        ui.separator().classes("my-2")
                        overview_note = ui.label().classes("text-sm")
                        with ui.expansion("Experiment observability").classes("w-full lab-panel border rounded-lg"):
                            observability_text = ui.column().classes("w-full gap-2 text-sm")
                        ui.label("Functional quality progression").classes("font-semibold mt-2")
                        chart = ui.echart({
                            "backgroundColor": "transparent", "textStyle": {"color": "#bfc7d2"},
                            "color": ["#75beff", "#83d6a4", "#e5c07b"],
                            "tooltip": {"trigger": "axis"}, "legend": {"bottom": 0, "textStyle": {"color": "#bfc7d2"}},
                            "grid": {"left": 36, "right": 12, "top": 14, "bottom": 54},
                            "xAxis": {"type": "category", "data": [], "axisLabel": {"color": "#bfc7d2"}},
                            "yAxis": {"type": "value", "min": 0, "max": 100, "axisLabel": {"color": "#bfc7d2"}, "splitLine": {"lineStyle": {"color": "#43464b"}}},
                            "series": [],
                        }).classes("w-full h-56")
                        limitations = ui.label().classes("t04-warn text-xs")
                    with ui.tab_panel(candidate_tab):
                        candidate_count = ui.label("No submissions").classes("t04-muted")
                        listing = ui.column().classes("w-full gap-2")
                    with ui.tab_panel(evaluation_tab):
                        feedback = ui.column().classes("w-full gap-3")
                        details_button = action_button("View detailed evaluation", role="general", icon="open_in_full",
                                                       on_click=lambda: open_evaluation()).classes("w-full mt-3").style("position: sticky; bottom: 0; z-index: 1")

    # Build the initial document before awaiting the connection. Render dynamic
    # geometry only after the NiceGUI client can execute JavaScript.
    await ui.context.client.connected()
    ui.run_javascript(f"""
        (() => {{
          const root = getHtmlElement({workspace.id});
          if (!root) return;
          const resize = () => root.style.setProperty('--t04-height',
              Math.max(240, window.innerHeight - root.getBoundingClientRect().top - 12) + 'px');
          resize();
          window.addEventListener('resize', resize);
        }})();
    """)

    def open_configuration():
        record = current["record"] or {}
        def overview():
            config = mapping(record.get("execution_configuration"))
            for key, value in config.items():
                ui.label(readable(key)).classes("t04-muted")
                ui.label(str(value)).classes("break-all")
            if not config:
                ui.label("No recorded configuration yet.").classes("t04-muted")
        def snapshot():
            _code_document(record.get("trusted_task_snapshot") or {})
        def provenance():
            _code_document(record.get("trusted_configuration") or {})
        _dialog("Experiment configuration", experiment_id, {"Execution settings": overview, "Trusted snapshot": snapshot, "Provenance": provenance})

    def open_activity():
        def log():
            events = history.activity(experiment_id, 100)
            if not events:
                ui.label("No recorded activity.").classes("t04-muted")
            for event in reversed(events):
                with ui.column().classes("t04-rule"):
                    event_type = event.get("event")
                    event_name = readable(event.get("capability") or event_type)
                    source = "External MCP" if event_type == "mcp_interaction" else "Runtime"
                    ui.label(f"{source} · {event_name}").classes("font-semibold")
                    duration = event.get("duration_seconds")
                    ui.label(f"{event.get('timestamp', '')} · {readable(event.get('operation_status'))}" +
                             (f" · {duration:.2f}s" if isinstance(duration, (int, float)) else "")).classes("t04-muted")
                    if event.get("detail") or event.get("error"):
                        ui.label(str(event.get("detail") or event.get("error"))).classes("text-sm break-words")
        _dialog("Activity log", experiment_id, {"Recent activity": log})

    def open_evaluation():
        if current["item"]:
            _evaluation_dialog(experiment_id, current["item"], current["evidence"])

    def select(sequence, user_action=True):
        if user_action:
            follow.value = False
        current["sequence"] = sequence
        refresh()

    def move(offset):
        sequences = [i["evaluation_sequence"] for i in current["items"]]
        if not sequences:
            return
        index = sequences.index(current["sequence"]) if current["sequence"] in sequences else len(sequences)-1
        select(sequences[max(0, min(len(sequences)-1, index+offset))])

    previous.on_click(lambda: move(-1))
    following.on_click(lambda: move(1))
    latest.on_click(lambda: select(current["items"][-1]["evaluation_sequence"]) if current["items"] else None)
    best_button.on_click(lambda: select(mapping((current["record"] or {}).get("best_candidate")).get("evaluation_sequence")))
    follow.on_value_change(lambda _: refresh())

    def update_feedback(item, evidence):
        payload = response_data(item)
        valid = item.get("validity") or item.get("outcome") or "unavailable"
        score = official_score(item)
        evaluation = recorded_evaluation(item, evidence)
        acceptance = evaluation.get("acceptance_status") or item.get("acceptance_status")
        violations, blocked, _ = mandatory_groups(payload, evidence)
        quality = mapping(evidence_projection(evidence).get("quality")) or mapping(payload.get("quality"))
        coverage = mapping(quality.get("coverage")).get("weighted")
        categories = quality_categories(payload, evidence)
        feedback.clear()
        with feedback:
            if not item:
                ui.label("Waiting for a candidate submission.").classes("t04-muted")
                return
            with ui.row().classes("w-full justify-between items-center"):
                ui.label(f"Candidate #{item.get('evaluation_sequence')}").classes("font-semibold")
                ui.label(readable(valid)).classes(status_class(valid) + " font-semibold text-sm")
            with ui.row().classes("items-baseline gap-1"):
                ui.label(score_text(score)).classes("t04-score")
                ui.label("/ 100").classes("t04-muted")
            ui.label("Official quality score" if score is not None else "Official score unavailable").classes("t04-muted")
            ui.label(f"Architectural acceptance: {readable(acceptance or 'unavailable')}").classes(
                status_class(acceptance or "unavailable") if acceptance else "t04-muted")
            ui.label(f"Combined final score: {score_text(evaluation.get('final_score'))} / 100").classes("t04-muted")
            ui.label(f"Execution: {readable(payload.get('execution_status', item.get('outcome')))}").classes("t04-muted")
            if isinstance(coverage, (int, float)) and not isinstance(coverage, bool):
                ui.label(f"Quality coverage: {coverage:.0%} · {readable(quality.get('status'))}").classes("t04-muted")
            if item.get("error") or item.get("parse_error"):
                ui.label(str(item.get("error") or item.get("parse_error"))).classes("t04-warn text-sm")
            ui.separator()
            ui.label("Mandatory evaluation").classes("font-semibold")
            if valid == "valid" and not violations and not blocked:
                ui.label("No failed mandatory rules").classes("t04-good text-sm")
            else:
                ui.label(f"{len(violations)} failed · {len(blocked)} blocked or undetermined" if
                         isinstance(payload.get("mandatory"), dict) or evidence else
                         "Mandatory evaluation unavailable").classes("t04-warn text-sm")
            for rule in (violations + blocked)[:3]:
                _rule(rule)
            ui.separator()
            ui.label("Architectural quality").classes("font-semibold")
            if score is None and categories:
                ui.label("Diagnostic scores only; no official score.").classes("t04-warn text-xs")
            for domain in categories:
                category = categories.get(domain, {})
                value = category.get("score")
                with ui.column().classes("w-full gap-1"):
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(category_label(domain)).classes("text-xs")
                        display = score_text(value) if value is not None else readable(category.get("status"))
                        ui.label(display).classes("text-xs tabular-nums")
                    if finite_score(value):
                        ui.linear_progress(value=value/100, color="primary", show_value=False).props("size=5px").classes("rounded")
            if not categories:
                ui.label("Domain scores unavailable.").classes("t04-muted")
            issues = rows(payload.get("quality_deficiencies", payload.get("quality_issues")))
            if issues:
                ui.label("Quality findings").classes("font-semibold")
                for rule in issues[:3]:
                    _rule(rule)

    def refresh():
        record = history.load(experiment_id)
        # Keep the last good view through a transient read error.
        if record is None:
            status.set_text("Record unavailable" if current["record"] else "Waiting for record")
            return
        if record != current["record"]:
            current["record_anchor"] = record.get("elapsed_seconds")
            current["anchor_time"] = time.monotonic()
        current["record"] = record
        items = history.evaluations(experiment_id, record=record)
        current["items"] = items
        sequences = [i["evaluation_sequence"] for i in items]
        if follow.value:
            current["sequence"] = sequences[-1] if sequences else None
        elif current["sequence"] not in sequences:
            current["sequence"] = None
        sequence = current["sequence"]
        index = sequences.index(sequence) if sequence in sequences else -1
        item = items[index] if index >= 0 else {}
        current["item"] = item
        config = mapping(record.get("execution_configuration"))
        summary = mapping(record.get("status_summary"))
        observability = history.observability_summary(experiment_id, record=record) or {}
        objective = mapping(observability.get("objective"))
        exploration = mapping(observability.get("exploration"))
        interactions = mapping(observability.get("interactions"))
        observability_key = (objective, exploration, interactions)
        if observability_key != current.get("observability_signature"):
            observability_text.clear()
            with observability_text:
                ui.label("Outcome").classes("font-semibold")
                target_state = ("achieved" if objective.get("target_achieved") is True else
                                "not achieved" if objective.get("target_achieved") is False else "unavailable")
                accepted = objective.get("architecturally_accepted")
                acceptance = "yes" if accepted is True else "none recorded" if accepted is False else "unavailable"
                ui.label(
                    f"Objective: {readable(objective.get('target_metric') or 'unavailable')} "
                    f"at {score_text(objective.get('target_quality_score'))} · "
                    f"Target: {target_state} · "
                    f"Architecturally accepted candidate: {acceptance}"
                ).classes("t04-muted")
                ui.label(
                    f"Termination: {readable(objective.get('termination_reason') or 'ongoing or unavailable')}"
                    + (f" · {objective.get('termination_detail')}" if objective.get("termination_detail") else "") + " · "
                    f"Rejected completion attempts: "
                    f"{objective.get('rejected_completion_count') if objective.get('rejected_completion_count') is not None else 'unavailable'}"
                ).classes("t04-muted")
                ui.label("Exploration").classes("font-semibold")
                ui.label(
                    f"{exploration.get('evaluations_consumed', '—')} evaluations · "
                    f"{exploration.get('distinct_candidates', '—')} distinct candidates · "
                    f"{exploration.get('repeated_candidate_evaluations', '—')} repeated candidate evaluations"
                ).classes("t04-muted")
                milestones = (
                    ("First foundational pass", exploration.get("first_valid_elapsed_seconds")),
                    ("First accepted candidate", exploration.get("first_accepted_elapsed_seconds")),
                    ("Target achieved", exploration.get("target_achieved_elapsed_seconds")),
                )
                ui.label(" · ".join(f"{name}: {duration_text(value)}" for name, value in milestones)).classes("t04-muted")
                ui.label("External MCP interactions").classes("font-semibold")
                if not interactions:
                    ui.label("Unavailable for this record.").classes("t04-muted")
                else:
                    by_capability = interactions.get("by_capability")
                    most_used = "unavailable"
                    if isinstance(by_capability, dict) and by_capability:
                        ranked = sorted(
                            ((name, count) for name, count in by_capability.items()
                             if isinstance(name, str) and isinstance(count, int) and not isinstance(count, bool)),
                            key=lambda item: (-item[1], item[0]),
                        )[:3]
                        most_used = ", ".join(f"{readable(name)} ({count})" for name, count in ranked) or "unavailable"
                    ui.label(
                        f"{interactions.get('total', '—')} calls · Most used: {most_used} · "
                        f"{interactions.get('request_bytes', '—')} request bytes · "
                        f"{interactions.get('response_bytes', '—')} response bytes"
                    ).classes("t04-muted")
                    ui.label(
                        f"Direct candidate requests: {interactions.get('direct_candidate_requests', '—')} · "
                        f"Reference requests: {interactions.get('reference_candidate_requests', '—')} · "
                        f"Repeated requests: {interactions.get('repeated_requests', '—')}"
                    ).classes("t04-muted")
                    ui.label(
                        f"Successful: {interactions.get('successful', '—')} · "
                        f"Rejected: {interactions.get('rejected', '—')} · "
                        f"Errors: {interactions.get('errors', '—')} · "
                        f"Unavailable: {interactions.get('unavailable', '—')}"
                    ).classes("t04-muted")
                    if interactions.get("repetition_complete") is False:
                        ui.label("Repeated request count is a lower bound after fingerprint tracking reached its limit.").classes("t04-muted")
            current["observability_signature"] = observability_key
        best = mapping(record.get("best_candidate"))
        best_sequence = best.get("evaluation_sequence")
        score = best.get("final_score")
        raw_score = best.get("quality_score")
        target = summary.get("target_quality_score", config.get("target_quality_score"))
        target = target if finite_score(target) else None
        run_status = record.get("status", "unknown")
        status.set_text("Active (recorded)" if run_status == "active" else readable(run_status))
        status.classes(remove="t04-good t04-bad t04-warn lab-accent", add=status_class(run_status))
        position.set_text(f"{sequence if sequence is not None else '—'} / {len(items)}")
        previous.set_enabled(index > 0)
        following.set_enabled(0 <= index < len(items)-1)
        latest.set_enabled(bool(items) and index != len(items)-1)
        best_button.set_enabled(best_sequence in sequences)
        details_button.set_enabled(bool(item))
        elapsed = record.get("elapsed_seconds")
        estimated = run_status == "active" and isinstance(current["record_anchor"], (int, float))
        if estimated:
            elapsed = current["record_anchor"] + max(0, time.monotonic()-current["anchor_time"])
        valid = summary.get("valid_candidate_count", record.get("valid_candidate_count", 0))
        no_score = summary.get("valid_candidates_without_score", record.get("valid_candidates_without_score", 0))
        best_acceptance = best.get("acceptance_status")
        target_metric = summary.get("target_metric", record.get("target_metric"))
        target_display = target if target_metric == "raw_functional_score" else None
        for name, value, sub in (
            ("Best candidate final score", score_text(score),
             f"Acceptance: {readable(best_acceptance or 'unavailable')} · Raw functional: {score_text(raw_score)} / 100 · Target metric: {target_metric or 'unavailable'} ({score_text(target_display)} / 100)"),
            ("Elapsed time", ("~" if estimated else "") + duration_text(elapsed), f"Budget: {duration_text(config.get('max_duration_seconds'))}"),
            ("Evaluations", f"{len(items)} / {config.get('max_evaluations', '—')}", "Submissions used"),
            ("Valid candidates", str(valid), f"{no_score} without official score"),
        ):
            metrics[name][0].set_text(value)
            metrics[name][1].set_text(sub)
        reason = record.get("termination_reason")
        target_name = "Raw functional quality target" if target_metric == "raw_functional_score" else "Recorded target"
        target_achieved = summary.get("target_achieved", record.get("target_achieved"))
        target_status = ("Target achievement unavailable" if target_achieved is None else
                         (f"{target_name} achieved" if target_achieved else
                          f"{target_name} not achieved"))
        accepted_available = summary.get("best_accepted_candidate_available")
        if not isinstance(accepted_available, bool):
            accepted_available = True if best_acceptance == "accepted" else False if best_acceptance in {"rejected", "unacceptable"} else None
        accepted_status = ("Best accepted candidate available" if accepted_available is True else
                           "No accepted candidate available" if accepted_available is False else
                           "Accepted candidate availability unknown")
        best_summary = (f" | Best accepted final score: {score_text(score)} / 100"
                        if accepted_available is True else
                        " | No accepted candidate" if accepted_available is False else "")
        overview_note.set_text(("Experiment has not started." if run_status == "prepared" else
                                readable(run_status) + " | " + target_status + " | " + accepted_status + best_summary) +
                               (f" | {readable(reason)}" if reason and run_status != "prepared" else ""))
        req = history.requirements(experiment_id, record=record)
        notes = list(record.get("reader_limitations") or [])
        if not req and not notes:
            notes.append("Trusted requirements snapshot unavailable.")
        if run_status == "active":
            notes.append("Active is the recorded status; the external process is not confirmed. Elapsed time is estimated.")
        limitations.set_text("\n".join(notes))
        candidate = history.candidate(experiment_id, item, record=record) if item else None
        message = ("Waiting for external AI to start this experiment." if run_status == "prepared" else
                   "Geometry unavailable for this submission" if item and not candidate else "Waiting for a candidate")
        geometry_key = (candidate, req, message)
        if geometry_key != current["shown"]:
            keep = current["shown"] is not None and current["shown"][0] is not None and candidate is not None
            canvas.show(candidate, req, message, preserve_camera=keep)
            current["shown"] = geometry_key
        evidence = history.evidence(experiment_id, item) or {} if item else {}
        current["evidence"] = evidence
        feedback_key = (item, evidence)
        if feedback_key != current["feedback_signature"]:
            update_feedback(item, evidence)
            current["feedback_signature"] = feedback_key
        list_key = (sequence, best_sequence, [(i["evaluation_sequence"], i.get("validity"), i.get("outcome"),
                                              recorded_evaluation(i, {}).get("acceptance_status") or i.get("acceptance_status"),
                                              official_score(i), recorded_evaluation(i, {}).get("final_score"),
                                              i.get("duration_seconds")) for i in items])
        if list_key != current["candidate_signature"]:
            candidate_count.set_text(f"{len(items)} submissions · {valid} valid")
            listing.clear()
            with listing:
                if not items:
                    ui.label("No submissions yet.").classes("t04-muted")
                for seq, validity, outcome, acceptance, quality_score, final_score, duration in reversed(list_key[2]):
                    active = seq == sequence
                    with action_button(role="subtle", on_click=lambda seq=seq: select(seq)).props(
                        f'no-caps unelevated aria-label="Inspect candidate {seq}"'
                    ).classes(
                        "t04-candidate" + (" t04-candidate-selected" if active else "")
                    ):
                        with ui.column().classes("gap-0 items-start"):
                            ui.label(f"#{seq}" + (" · Best" if seq == best_sequence else "")).classes("font-semibold text-sm")
                            ui.label(readable(acceptance or validity or outcome)).classes(status_class(acceptance or validity or outcome) + " text-xs")
                        with ui.column().classes("gap-0 items-end"):
                            ui.label(score_text(quality_score)).classes("font-semibold text-base")
                            ui.label(f"Functional · final {score_text(final_score)}").classes("t04-muted text-xs")
                            ui.label(f"{duration:.2f}s" if isinstance(duration, (int,float)) else "—").classes("t04-muted")
            current["candidate_signature"] = list_key
        data = quality_progression(items)
        chart_key = (data, target_display, target_metric)
        if chart_key != current["chart_signature"]:
            chart.options["xAxis"]["data"] = [str(v) for v in data["sequence"]]
            chart.options["series"] = [
                {"name": "Raw functional quality", "type": "line", "connectNulls": False, "data": data["score"]},
                {"name": "Best accepted · functional", "type": "line", "connectNulls": True, "data": data.get("best", [])},
                {"name": "Combined final score", "type": "line", "connectNulls": False, "data": data.get("final_score", [])},
                {"name": "Best accepted · final", "type": "line", "connectNulls": True, "data": data.get("best_final", [])},
                {"name": "Raw functional target", "type": "line", "symbol": "none", "lineStyle": {"type": "dashed"}, "data": [target_display]*len(items)},
            ]
            chart.update()
            current["chart_signature"] = chart_key

    previous.disable()
    following.disable()
    latest.disable()
    best_button.disable()
    details_button.disable()
    update_feedback({}, {})
    canvas.show(None, None, "Waiting for a candidate")
    refresh()
    ui.timer(1.0, refresh)
