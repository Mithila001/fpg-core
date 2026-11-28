"""Setup and results for the full generation experiment."""

import json
from datetime import UTC, datetime
from typing import Any

from nicegui import run, ui
from sqlalchemy import select

from fpg_lab.core.settings import ROOT
from fpg_lab.database.models import P02Run
from fpg_lab.database.serialization import row_document
from fpg_lab.inputs import FloorPlanRequest, P02AInput
from fpg_lab.services.common import FloorPlanTemplateService, SystemConfigurationService
from fpg_lab.services.p02a import P02AService
from fpg_lab.ui.components import (
    action_button,
    db_call,
    editor_value,
    json_panel,
    notify_error,
    set_editor,
    shell,
)
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization import figures


async def setup_page(runtime):
    shell("P-02-A · Full floor plan generation", compact=True)
    configs, templates, history = await db_call(
        runtime,
        lambda session: (
            [
                row_document(x)
                for x in SystemConfigurationService(session, runtime.codec).list(
                    limit=500, offset=0
                )[0]
            ],
            [
                row_document(x)
                for x in FloorPlanTemplateService(session).list(limit=500, offset=0)[0]
            ],
            [
                row_document(x)
                for x in session.scalars(select(P02Run).order_by(P02Run.id.desc()).limit(50))
            ],
        ),
    )
    selected = templates[0] if templates else None
    initial_request = (
        selected["template_data"]
        if selected
        else json.loads(
            (ROOT / "seed/floor_plan_template.example.json").read_text(encoding="utf-8")
        )["template_data"]
    )
    with ui.element("div").classes("lab-setup-grid"):
        with ui.column().classes("lab-setup-sidebar order-2"):
            profile = ui.select(
                {x["id"]: x["name"] for x in configs},
                value=next((x["id"] for x in configs if x["is_active"]), None),
                label="System configuration",
            ).classes("w-full")
            template = ui.select(
                {x["id"]: x["name"] for x in templates},
                value=selected["id"] if selected else None,
                label="Load template",
            ).classes("w-full")
            trials = ui.number("Candidate trials", value=100, min=1, precision=0)
            candidate_score = ui.number("Candidate target score", value=70, min=0, max=100)
            plan_score = ui.number("Floor-plan target score", value=85, min=0, max=100)
            attempts = ui.number("Attempts per candidate", value=2, min=1, precision=0)
            rounds = ui.number("Refinement rounds", value=1, min=0, precision=0)
            seconds = ui.number("Overall time limit (seconds)", value=120, min=0.01)
            debug = ui.checkbox("Store detailed diagnostics", value=True)
            feedback = ui.label().classes("text-amber-300")
        with ui.column().classes("lab-setup-main order-1 w-full"):
            ui.label("Floor-plan requirements").classes("text-lg font-semibold")
            editor = ui.json_editor(
                {"content": {"json": initial_request}},
                schema=FloorPlanRequest.model_json_schema(),
            ).classes("nicegui-json-editor w-full min-h-96")

    def load_template():
        match = next((item for item in templates if item["id"] == template.value), None)
        if match:
            set_editor(editor, match["template_data"])

    template.on_value_change(load_template)

    async def submit(start):
        try:

            def integer(value):
                if value is None or int(value) != value:
                    raise ValueError("Trial, attempt and refinement counts must be integers")
                return int(value)

            payload = P02AInput.model_validate(
                {
                    "floor_plan_request": await editor_value(editor),
                    "system_configuration_id": profile.value,
                    "trial_count": integer(trials.value),
                    "ideal_candidate_score": candidate_score.value,
                    "ideal_floor_plan_score": plan_score.value,
                    "attempts_per_candidate": integer(attempts.value),
                    "refinement_rounds": integer(rounds.value),
                    "time_limit_seconds": seconds.value,
                    "should_save": debug.value,
                }
            )
            feedback.set_text("Valid requirements")
            if start:
                identifier = await run.io_bound(
                    runtime.start_experiment, "p02a", payload.model_dump(mode="json")
                )
                ui.navigate.to(f"/experiments/p02a/runs/{identifier}")
        except Exception as exc:
            feedback.set_text(str(exc))

    with ui.row():
        action_button("Validate", role="general", on_click=lambda: submit(False))
        action_button("Start generation", role="main", on_click=lambda: submit(True))
    ui.label("Recent runs").classes("text-lg font-semibold mt-4")
    for item in history:
        ui.link(
            f"#{item['id']} · {item['status']} · {item['outcome'] or '—'}",
            f"/experiments/p02a/runs/{item['id']}",
        )


async def run_page(runtime, run_id):
    workspace = ResultWorkspace(
        f"P-02-A run #{run_id}",
        back_link="/experiments/p02a",
        views=("Canvas", "Candidates", "Attempts", "Scoring", "Traffic", "Diagnostics"),
    )
    with workspace.controls:
        status = ui.label().classes("font-semibold")
        progress = ui.label().classes("text-sm")
        clock = ui.label().classes("text-sm")
        choice = ui.select({}, label="Inspect attempt").classes("w-full")
        cancel = action_button("Cancel", role="general")
        copy = action_button("Copy final floor plan", role="subtle")
    areas = {
        name: workspace.main(name)
        for name in ("Canvas", "Candidates", "Attempts", "Scoring", "Traffic", "Diagnostics")
    }
    areas["Canvas"].classes("lab-replay-pane")
    data: dict[str, Any] = {"run": None, "candidates": [], "attempts": [], "snapshot": None}

    async def refresh():
        try:

            def read(session):
                service = P02AService(session)
                item = service.get_experiment(run_id)
                candidates, attempts = service.observations(run_id)
                return (
                    row_document(item),
                    [row_document(x) for x in candidates],
                    [row_document(x) for x in attempts],
                )

            item, candidates, attempts = await db_call(runtime, read)
            snapshot = (item, candidates, attempts)
            changed = data["snapshot"] != snapshot
            data.update(run=item, candidates=candidates, attempts=attempts, snapshot=snapshot)
            status.set_text(
                f"{item['status']} · {item['outcome'] or item['current_stage'] or 'queued'}"
            )
            progress.set_text(
                f"Candidates {item['candidate_count']}/{item['settings']['trial_count']} · attempts {item['attempt_count']} · best candidate {item['best_candidate_score']} · best plan {item['best_floor_plan_score']}"
            )
            if item["started_at"]:
                start = datetime.fromisoformat(item["started_at"].replace("Z", "+00:00"))
                if start.tzinfo is None:
                    start = start.replace(tzinfo=UTC)
                elapsed = (
                    item["compute_seconds"]
                    if item["compute_seconds"] is not None
                    else max(0, (datetime.now(UTC) - start).total_seconds())
                )
                clock.set_text(
                    f"Elapsed {elapsed:.1f}s · remaining {max(0, item['settings']['time_limit_seconds'] - elapsed):.1f}s"
                )
            cancel.set_enabled(item["status"] in ("queued", "running"))
            copy.set_enabled(item["best_attempt_id"] is not None)
            options = {
                x[
                    "id"
                ]: f"Candidate {next((c['number'] for c in candidates if c['id'] == x['candidate_id']), '?')} · attempt {x['number']} · {x['status']}"
                for x in attempts
            }
            selected = (
                choice.value
                if choice.value in options
                else item["best_attempt_id"] or (next(iter(options), None))
            )
            if changed:
                choice.options = options
                choice.value = selected
                choice.update()
                render()
            if item["status"] not in ("queued", "running", "termination_requested"):
                timer.deactivate()
        except Exception as exc:
            timer.deactivate()
            notify_error(exc)

    def render():
        item, candidates, attempts = data["run"], data["candidates"], data["attempts"]
        if item is None:
            return
        attempt = next((x for x in attempts if x["id"] == choice.value), None)
        for area in areas.values():
            area.clear()
        with areas["Canvas"]:
            stages = (attempt or {}).get("data", {}).get("stages", [])
            stage_options = {i: stage["name"] for i, stage in enumerate(stages)}
            if stage_options:
                stage_select = ui.select(stage_options, value=max(stage_options), label="Stage")
                chart = (
                    ui.plotly(figures.floor_plan(None))
                    .classes("lab-primary-plot")
                    .style("height: 0")
                )

                def show_stage():
                    stage = stages[stage_select.value]
                    plan = ((stage.get("data") or {}).get("result") or {}).get("floor_plan")
                    chart.figure = figures.floor_plan(plan)
                    chart.figure.update_layout(
                        showlegend=False, title=None, margin=dict(l=50, r=20, t=10, b=50)
                    )
                    chart.update()

                stage_select.on_value_change(show_stage)
                show_stage()
            else:
                ui.label("No plan snapshot for this attempt.")
        with areas["Candidates"]:
            for candidate in candidates:
                json_panel(
                    f"Trial {candidate['number']} · {candidate['status']} · score {candidate['score']} · {candidate['acceptance_reason'] or 'not accepted'}",
                    candidate,
                )
        with areas["Attempts"]:
            for row in attempts:
                json_panel(
                    f"Attempt {row['id']} · {row['status']} · critical {row['passed_critical']} · score {row['score']}",
                    row,
                )
        with areas["Scoring"]:
            json_panel("Score breakdown", (attempt or {}).get("data", {}).get("scoring"))
        with areas["Traffic"]:
            scoring = (attempt or {}).get("data", {}).get("scoring") or {}
            evaluations = (scoring.get("details") or {}).get("evaluator_results", [])
            traffic = next(
                (x for x in evaluations if x.get("evaluator_key") == "floor_traffic_quality"), None
            )
            portable = (attempt or {}).get("data", {}).get("portable") or {}
            if traffic and portable.get("floor_plan"):
                chart = figures.floor_plan(portable["floor_plan"])
                for rule in (traffic.get("visualization_payload") or {}).get("rules", []):
                    for route in rule.get("routes", []):
                        points = route.get("points") or []
                        if points:
                            chart.add_scatter(
                                x=[p[0] for p in points],
                                y=[p[1] for p in points],
                                mode="lines+markers",
                                name=f"{route['source_id']} → {route['destination_id']}",
                            )
                ui.plotly(chart).classes("lab-primary-plot")
            json_panel("Traffic evaluation and paths", traffic)
        with areas["Diagnostics"]:
            json_panel("Execution and provenance", item)

    def copy_plan():
        best = next(
            (x for x in data["attempts"] if x["id"] == data["run"]["best_attempt_id"]), None
        )
        if best:
            ui.run_javascript(
                f"navigator.clipboard.writeText({json.dumps(json.dumps(best['data']['portable']))})"
            )
            ui.notify("Floor plan copied")

    async def terminate():
        await db_call(runtime, lambda session: P02AService(session).request_termination(run_id))
        await refresh()

    choice.on_value_change(render)
    cancel.on_click(terminate)
    copy.on_click(copy_plan)
    timer = ui.timer(1, refresh, immediate=False)
    await refresh()
