"""NiceGUI interface for submitting and inspecting T-04-A evaluations."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

from infrastructure.evaluation import (
    evaluate,
    load_policy_file,
    parse_candidate_json,
    parse_requirements_json,
    parse_requirements_toml,
    project,
    validate_requirements,
)
from infrastructure.evaluation.contracts import ContractError
from infrastructure.evaluation.domain import Requirements, thaw
from infrastructure.visualization import FloorPlanCanvas
from nicegui import app, run, ui

from fpg_lab.foundation.activity import activity
from fpg_lab.ui.components import action_button, editor_value, set_editor, shell

from .__main__ import ROOT

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="t04a-evaluation")
_POLICY_PATH = ROOT / "configuration.default.toml"
_ACTIVE_EVALUATION = False
_RULE_DOMAIN = {
    **dict.fromkeys(("SH-01", "SH-02", "SH-03", "SH-04", "SI-01", "SI-02", "SI-03", "UT-03"), "DM"),
    **dict.fromkeys(("FP-03", "FP-04", "FP-05"), "FP"),
    **dict.fromkeys(("EX-03", "PL-01", "PL-02", "EX-04", "EX-05", "EX-06"), "EX"),
    **dict.fromkeys(("OP-08", "OP-09", "OP-10", "OP-11", "OP-12"), "OP"),
    **dict.fromkeys(("UT-02", "CI-06", "CI-07", "CI-08", "CI-09", "RE-01"), "CI"),
    **dict.fromkeys(("RE-02", "RE-03"), "RE"),
}


def _requirements_document(value: Requirements) -> dict:
    return {
        "schema_version": 1,
        "units": "project",
        "size": value.size,
        "buildable": {
            "front": value.front,
            "polygon": [[float(p.x), float(p.y)] for p in value.buildable.vertices],
        },
        "rooms": [
            {key: item for key, item in {
                "id": room.id, "type": room.type.value, "size": room.size,
                "attached_to": room.attached_to,
            }.items() if item is not None}
            for room in value.rooms
        ],
        **({"max_occupied_area": float(value.max_occupied_area)}
           if value.max_occupied_area is not None else {}),
        **({"required_openings": [list(pair) for pair in value.required_openings]}
           if value.required_openings else {}),
    }


def _preset(name: str) -> dict:
    path = ROOT / ("requirements.average.toml" if name == "Average" else "requirements.default.toml")
    return _requirements_document(parse_requirements_toml(path.read_text(encoding="utf-8")))


def _candidate_fixture(name: str) -> dict:
    path = ROOT / "fixtures" / f"{name}.candidate.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _requirements_fixture() -> dict:
    return json.loads((ROOT / "fixtures" / "valid_no_hallway.requirements.json").read_text(encoding="utf-8"))


def _evaluate_snapshot(candidate_text: str, requirements_text: str) -> tuple[dict, dict, dict, dict]:
    candidate = parse_candidate_json(candidate_text)
    requirements = parse_requirements_json(requirements_text)
    policy = load_policy_file(_POLICY_PATH)
    validate_requirements(requirements, policy)
    result = evaluate(candidate, requirements, policy=policy)
    snapshot = {
        "id": uuid4().hex,
        "candidate": candidate_text,
        "requirements": requirements_text,
        "policy": json.dumps(thaw(policy.data), sort_keys=True, ensure_ascii=False),
        "result": project(result, "detailed"),
    }
    return project(result, "compact"), snapshot["result"], {
        "candidate_fingerprint": result.provenance.candidate_fingerprint,
        "requirements_fingerprint": result.provenance.requirements_fingerprint,
        "policy_fingerprint": result.policy_fingerprint,
        "policy_profile": policy.profile_id,
    }, snapshot



def _state() -> dict:
    state = app.storage.tab.get("t04a_state")
    if not isinstance(state, dict):
        state = {
            "requirements": _requirements_fixture(),
            "candidate": _candidate_fixture("valid_no_hallway"),
            "result": None,
            "submitted": None,
            "stale": False,
        }
        app.storage.tab["t04a_state"] = state
    return state


async def input_view() -> None:
    shell("T-04-A · Independent Floor Plan Evaluation", back_link="/experiments/t04a")
    ui.dark_mode().enable()
    open_results_handler = None
    ui.add_head_html("""<style>
      .t04a-grid { display:grid; grid-template-columns:minmax(0,1fr) minmax(310px,360px); gap:12px; width:100%; min-height:calc(100dvh - 145px); }
      .t04a-canvas-panel,.t04a-side { min-width:0; padding:12px; background:#252526; border:1px solid #3c3c3c; border-radius:5px; }
      .t04a-canvas-panel { display:flex; flex-direction:column; min-height:560px; }
      .t04a-side { max-height:calc(100dvh - 145px); overflow-y:auto; }
      .t04a-canvas-panel .t04a-canvas-shell { flex:1; min-height:470px; }
      .t04a-editor { width:100%; min-height:220px; }
      @media(max-width:1000px){.t04a-grid{grid-template-columns:minmax(0,1fr) 320px;}}
      @media(max-width:800px){.t04a-grid{grid-template-columns:1fr}.t04a-side{max-height:none}.t04a-canvas-panel{min-height:450px}}
    </style>""")
    with ui.row().classes("w-full items-center justify-between mb-2"):
        ui.label("Floor Plan Input").classes("text-2xl font-semibold")
        ui.link("AI Experiments", "/experiments/t04a/ai-experiments").classes("text-sm")
        action_button("Evaluation Results →", role="subtle", on_click=lambda: open_results_handler()).props("dense")
    async def build_page() -> None:
        nonlocal open_results_handler
        state = _state()
        with ui.element("div").classes("t04a-grid"):
            with ui.column().classes("t04a-canvas-panel"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Submitted geometry").classes("font-semibold")
                    with ui.row().classes("gap-1"):
                        action_button(icon="remove", role="subtle", on_click=lambda: canvas.camera("out")).props("dense")
                        action_button(icon="add", role="subtle", on_click=lambda: canvas.camera("in")).props("dense")
                        action_button("Fit", role="subtle", on_click=lambda: canvas.camera("fit")).props("dense")
                canvas = FloorPlanCanvas()
                canvas.show(None, None, "Load an example or preview candidate geometry")
                ui.label("10 project units = 1 m · Front is shown at the bottom when the requirements face south.").classes("text-xs lab-muted")
            with ui.column().classes("t04a-side"):
                ui.label("Requirements").classes("text-lg font-semibold")
                preset = ui.select(["Full", "Average", "Example"], value="Example", label="Bundled preset").classes("w-full")
                req_editor = ui.json_editor({"content": {"json": deepcopy(state["requirements"])}}).classes("t04a-editor")
                req_editor.on_change(lambda _: mark_stale())
                req_error = ui.label().classes("text-negative text-sm")
                ui.label("Candidate JSON").classes("text-lg font-semibold mt-2")
                with ui.row().classes("w-full items-center"):
                    example = ui.select(["valid_no_hallway", "valid_l_shape", "invalid_outside_boundary"],
                                        value="valid_no_hallway", label="Example").classes("grow")
                    action_button("Load", role="general", on_click=lambda: load_candidate()).props("dense")
                candidate_editor = ui.json_editor({"content": {"json": deepcopy(state["candidate"])}}).classes("t04a-editor")
                candidate_editor.on_change(lambda _: mark_stale())
                input_error = ui.label().classes("text-negative text-sm")
                stale_label = ui.label().classes("text-warning text-sm")
                with ui.row().classes("w-full items-center justify-between"):
                    action_button("Clear", role="subtle", on_click=lambda: clear_candidate())
                    action_button("Preview", role="general", on_click=lambda: preview())
                    evaluate_button = action_button("Evaluate", role="main", on_click=lambda: execute())
                policy_error = ui.label().classes("text-negative text-sm")
                with ui.expansion("Active policy configuration").classes("w-full"):
                    try:
                        policy = load_policy_file(_POLICY_PATH)
                        ui.label(f"{policy.profile_id} · {policy.fingerprint}").classes("text-xs lab-muted")
                        ui.code(_POLICY_PATH.read_text(encoding="utf-8"), language="toml").classes("w-full max-h-64 overflow-auto")
                    except Exception as exc:
                        policy_error.set_text(f"Policy configuration error: {exc}")

        async def open_results():
            try:
                state["candidate"], state["requirements"] = await current_documents()
            except Exception:
                pass
            app.storage.tab["t04a_state"] = state
            ui.navigate.to("/experiments/t04a/results")

        open_results_handler = open_results

        def mark_stale():
            state["revision"] = state.get("revision", 0) + 1
            state["stale"] = state["result"] is not None
            stale_label.set_text("Previous evaluation is stale. Evaluate the current inputs to replace it." if state["stale"] else "")
            app.storage.tab["t04a_state"] = state

        async def load_candidate():
            try:
                document = _candidate_fixture(example.value)
                set_editor(candidate_editor, document)
                requirements = _requirements_fixture()
                set_editor(req_editor, requirements)
                preset.set_value("Example")
                state["candidate"] = document
                state["requirements"] = requirements
                mark_stale()
                await preview()
            except (OSError, ValueError, KeyError) as exc:
                input_error.set_text(f"Example cannot be loaded: {exc}")

        def clear_candidate():
            document = {"schema_version": 1, "rooms": [], "openings": []}
            set_editor(candidate_editor, document)
            state["candidate"] = document
            canvas.show(None, None, "Candidate cleared")
            mark_stale()

        async def current_documents():
            return await editor_value(candidate_editor), await editor_value(req_editor)

        async def preview():
            input_error.set_text("")
            req_error.set_text("")
            try:
                candidate_doc, req_doc = await current_documents()
                candidate = parse_candidate_json(json.dumps(candidate_doc, ensure_ascii=False))
            except Exception as exc:
                input_error.set_text(f"Candidate preview unavailable: {exc}")
                return
            try:
                requirements = parse_requirements_json(json.dumps(req_doc, ensure_ascii=False))
                validate_requirements(requirements, load_policy_file(_POLICY_PATH))
            except Exception as exc:
                req_error.set_text(f"Requirements preview unavailable: {exc}")
                return
            canvas.show(candidate, requirements)
            state["candidate"], state["requirements"] = candidate_doc, req_doc

        async def execute():
            global _ACTIVE_EVALUATION
            if state.get("running") or _ACTIVE_EVALUATION:
                ui.notify("An evaluation is already running in this workspace.", type="warning")
                return
            _ACTIVE_EVALUATION = True
            state["running"] = True
            evaluate_button.disable()
            input_error.set_text("")
            req_error.set_text("")
            try:
                candidate_doc, req_doc = await current_documents()
                candidate_text = json.dumps(candidate_doc, ensure_ascii=False)
                requirements_text = json.dumps(req_doc, ensure_ascii=False)
                try:
                    policy = load_policy_file(_POLICY_PATH)
                except ContractError as exc:
                    policy_error.set_text(f"Policy configuration error: {exc}")
                    return
                try:
                    validate_requirements(parse_requirements_json(requirements_text), policy)
                except ContractError as exc:
                    req_error.set_text(f"Requirements: {exc}")
                    return
                submitted_revision = state.get("revision", 0)
                future = activity.submit(_EXECUTOR, _evaluate_snapshot, candidate_text, requirements_text)
                compact, detailed, provenance, snapshot = await run.io_bound(future.result)
                current_candidate, current_requirements = await current_documents()
                state.update(candidate=current_candidate, requirements=current_requirements,
                             result={"compact": compact, "detailed": detailed}, submitted=provenance,
                             snapshot_id=snapshot["id"], snapshot=snapshot, stale=state.get("revision", 0) != submitted_revision)
                app.storage.tab["t04a_state"] = state
                canvas.show(parse_candidate_json(candidate_text), parse_requirements_json(requirements_text))
                ui.navigate.to("/experiments/t04a/results")
            except Exception as exc:
                input_error.set_text(f"Evaluation failed: {exc}")
            finally:
                state["running"] = False
                _ACTIVE_EVALUATION = False
                app.storage.tab["t04a_state"] = state
                evaluate_button.enable()

        preset.on_value_change(lambda event: apply_preset(event.value))

        def apply_preset(name):
            value = _requirements_fixture() if name == "Example" else _preset(name)
            set_editor(req_editor, value)
            state["requirements"] = value
            mark_stale()

        try:
            canvas.show(parse_candidate_json(json.dumps(state["candidate"])),
                        parse_requirements_json(json.dumps(state["requirements"])))
        except Exception:
            pass

    ui.context.client.on_connect(build_page)


def _finding_text(finding: dict) -> str:
    parts = [f"{finding.get('rule_id', finding.get('code', 'Rule'))}: {finding.get('message', '')}"]
    if finding.get("subjects"):
        parts.append("Subjects: " + ", ".join(finding["subjects"]))
    if finding.get("actual") is not None:
        parts.append(f"Actual: {finding['actual']}" + (f" {finding['units']}" if finding.get("units") else ""))
    if finding.get("expected") is not None:
        parts.append(f"Expected: {finding['expected']}" + (f" {finding['units']}" if finding.get("units") else ""))
    return " · ".join(parts)


def _evaluation_summary(report: dict) -> tuple[str, ...]:
    evaluation = report.get("evaluation", {})

    def stage_line(label: str, key: str) -> str:
        stage = evaluation.get(key) or {}
        status = stage.get("status", "unavailable")
        if status in {"blocked", "undetermined", "error"}:
            status = f"incomplete ({status})"
        elif status.startswith("skipped"):
            status = "skipped"
        reason = stage.get("reason")
        return f"{label}: {status}" + (f" - {reason}" if reason else "")

    ceiling = evaluation.get("critical_score_ceiling")
    satisfaction = evaluation.get("critical_satisfaction")
    restricted = ceiling * satisfaction if isinstance(ceiling, (int, float)) and isinstance(satisfaction, (int, float)) else None

    def score(value: object) -> str:
        return f"{value:.2f} / 100" if isinstance(value, (int, float)) else "Unavailable"

    return (
        stage_line("Foundational validation", "foundational"),
        stage_line("Critical architectural acceptance", "critical"),
        f"Architectural acceptance: {evaluation.get('acceptance_status', report.get('acceptance_status', 'unavailable'))}",
        stage_line("Functional quality", "functional"),
        f"Restricted critical score: {score(restricted)}" + (f" (ceiling {ceiling:g})" if restricted is not None else ""),
        f"Raw functional score: {score(evaluation.get('raw_functional_score'))}",
        f"Combined final score: {score(evaluation.get('final_score'))}",
    )


async def results_view() -> None:
    shell("T-04-A · Evaluation Results", back_link="/experiments/t04a/manual")
    ui.dark_mode().enable()
    with ui.row().classes("w-full items-center justify-between"):
        ui.label("Evaluation Results").classes("text-2xl font-semibold")
        ui.link("← Floor Plan Input", "/experiments/t04a/manual").classes("text-sm")
    async def build_page() -> None:
        state = _state()
        result = state.get("result")
        if not result:
            ui.label("No evaluation has been submitted in this session.")
            action_button("Open Floor Plan Input", role="main", on_click=lambda: ui.navigate.to("/experiments/t04a/manual"))
            return
        report = result["detailed"]
        status = report.get("validity", "undetermined").upper()
        try:
            current_policy = load_policy_file(_POLICY_PATH)
            if current_policy.fingerprint != state.get("submitted", {}).get("policy_fingerprint"):
                state["stale"] = True
        except ContractError:
            state["stale"] = True
        app.storage.tab["t04a_state"] = state
        if state.get("stale"):
            ui.label("STALE · Inputs or policy changed after this evaluation was submitted.").classes("text-warning font-semibold")
        with ui.row().classes("w-full gap-3"):
            with ui.card().classes("lab-panel grow").props("flat bordered"):
                ui.label(f"Validity: {status}").classes("text-xl font-bold " + ("text-positive" if status == "VALID" else "text-negative" if status == "INVALID" else "text-warning"))
                ui.label(f"Execution: {report.get('execution_status', 'Unavailable')}")
                for line in _evaluation_summary(report):
                    ui.label(line)
                ui.label(f"Quality completeness: {report.get('quality', {}).get('status', 'Unavailable')}")
                coverage = report.get("quality", {}).get("coverage") or {}
                if isinstance(coverage, dict):
                    weighted = coverage.get("weighted", 0)
                    ui.label(f"Quality coverage: {weighted:.0%} · {coverage.get('measured_weight', 0)} / {coverage.get('enabled_weight', 0)} weight")
                mandatory_rules = report.get("mandatory", {}).get("rules", [])
                passed = sum(rule.get("status") == "pass" for rule in mandatory_rules)
                blocked = sum(rule.get("status") in {"blocked", "undetermined", "error"} for rule in mandatory_rules)
                ui.label(f"Mandatory checks: {passed} passed / {len(mandatory_rules)} · {blocked} blocked or incomplete")
        with ui.expansion("Mandatory evaluation", value=True).classes("w-full lab-panel border rounded-lg"):
            mandatory = report.get("mandatory", {})
            rules = mandatory.get("rules", [])
            for heading, selected in (
                ("Violations", [rule for rule in rules if rule.get("status") == "fail"]),
                ("Blocked or incomplete", [rule for rule in rules if rule.get("status") in {"blocked", "undetermined", "error"}]),
                ("Passed", [rule for rule in rules if rule.get("status") == "pass"]),
                ("Not applicable", [rule for rule in rules if rule.get("status") == "not_applicable"]),
            ):
                with ui.expansion(f"{heading} ({len(selected)})"):
                    for rule in selected:
                        ui.label(f"{rule.get('rule_id')} · {rule.get('status')}").classes("font-medium")
                        for finding in rule.get("findings", []):
                            ui.label(_finding_text(finding)).classes("text-sm")
                        if rule.get("reason"):
                            ui.label(rule["reason"]).classes("text-sm text-warning")
        with ui.expansion("Architectural quality", value=True).classes("w-full lab-panel border rounded-lg"):
            quality = report.get("quality", {})
            domains = quality.get("domains", {})
            weights = quality.get("domain_weights", {})
            contributions = quality.get("weights", {})
            for name, score in domains.items():
                label = name.replace("_", " ").title()
                weight = weights.get(name, "—") if isinstance(weights, dict) else "—"
                domain_contribution = sum(
                    value.get("contribution", 0) for rule_id, value in contributions.items()
                    if _RULE_DOMAIN.get(rule_id) == name and value.get("contribution") is not None
                ) if isinstance(contributions, dict) else None
                contribution_label = f" · contribution {domain_contribution:.2f}" if domain_contribution is not None else ""
                with ui.expansion(f"{label} · {score if score is not None else 'Unavailable'} · weight {weight}{contribution_label}"):
                    for rule in quality.get("rules", []):
                        if _RULE_DOMAIN.get(rule.get("rule_id")) != name:
                            continue
                        raw_score = rule.get("raw_score")
                        score_text = f"{raw_score:.2f}" if isinstance(raw_score, (int, float)) else "—"
                        ui.label(f"{rule.get('rule_id')} · {rule.get('status')} · raw score {score_text} · {rule.get('applicability', 'applicable')}").classes("font-medium")
                        for finding in rule.get("findings", []):
                            ui.label(_finding_text(finding)).classes("text-sm lab-muted")
                        if rule.get("reason"):
                            ui.label(rule["reason"]).classes("text-sm text-warning")
                        if rule.get("measurements"):
                            ui.code(json.dumps(rule["measurements"], indent=2, ensure_ascii=False), language="json").classes("w-full max-h-40 overflow-auto")
        with ui.expansion("Findings").classes("w-full lab-panel border rounded-lg"):
            for finding in report.get("findings", []):
                ui.label(_finding_text(finding)).classes("text-sm")
        for title, key in (("Compact evaluation data", "compact"), ("Detailed evaluation data", "detailed")):
            text_value = json.dumps(result[key], indent=2, ensure_ascii=False)
            with ui.expansion(title).classes("w-full lab-panel border rounded-lg"):
                with ui.row().classes("w-full justify-end"):
                    action_button("Copy JSON", role="subtle", on_click=lambda text_value=text_value: ui.clipboard.write(text_value))
                ui.code(text_value, language="json").classes("w-full max-h-96 overflow-auto")
        submitted = state.get("submitted", {})
        ui.label("Submission fingerprints").classes("text-sm font-semibold mt-2")
        ui.label(f"Immutable evaluation snapshot: {state.get('snapshot_id', 'Unavailable')}").classes("text-xs lab-muted break-all")
        ui.label(" · ".join(f"{key.replace('_fingerprint', '')}: {value}" for key, value in submitted.items())).classes("text-xs lab-muted break-all")

    ui.context.client.on_connect(build_page)

