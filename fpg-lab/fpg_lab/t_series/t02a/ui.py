"""T02A setup, persistent browser-session draft, and native canvas workspace."""
import importlib.util
import json
import re

from nicegui import ui
from fpg_lab.database.serialization import row_document
from fpg_lab.services.common import FloorPlanTemplateService
from fpg_lab.ui.components import action_button, db_call, shell
from fpg_lab.ui.result_layout import ResultWorkspace
from fpg_lab.visualization.figures import ROOM_COLORS

from . import storage
from .config import Settings, read_config, with_seeding_defaults
from .seeding_ui import seeding_editor


def field(widget, hint=None):
    widget.props("dense outlined").classes("w-full")
    if hint:
        widget.tooltip(hint)
    return widget


async def setup_page(runtime):
    from .canvas import install
    shell("T-02-A · Sequence Pair Candidate Search",compact=True,back_link="/")
    install()
    available=importlib.util.find_spec("ribs") is not None
    if not available:
        ui.label("Install: python -m pip install -r fpg_lab/t_series/t02a/requirements.txt").classes("text-orange-300")
    try:
        templates=await db_call(runtime,lambda session:[
            row_document(r) for r in FloorPlanTemplateService(session).list(limit=500,offset=0)[0]])
    except Exception as exc:
        ui.label(str(exc)).classes("text-red-300")
        return
    default=next((r for r in templates if r["name"]=="Full Template (Default)"),templates[0] if templates else None)
    with ui.element("div").classes("lab-setup-grid t02a-setup"):
        with ui.column().classes("lab-setup-main"):
            with ui.row().classes("w-full items-center justify-between gap-2"):
                ui.label("Experiment input").classes("text-lg font-semibold")
                save_results=ui.switch("Save results",value=True).props("dense").classes("text-sm")
                save_results.tooltip("Off: keep this run in server memory until the next T02A run or Lab restart. Temporary observations are limited to 128 MiB.")
            def choose_template(event):
                selected=next((r for r in templates if r["id"]==event.value),None)
                if selected:
                    request.set_value(json.dumps(selected["template_data"],indent=2))
            template=field(ui.select({r["id"]:r["name"] for r in templates},
                value=default["id"] if default else None,label="Request template",
                on_change=choose_template),"Edits apply to this run only.")
            request=ui.textarea("Floor plan request JSON",value=json.dumps(default["template_data"],indent=2) if default else "{}").classes("w-full").props(
                'outlined input-style="font-family:monospace; min-height:360px; max-height:55vh; overflow-y:auto"')
        with ui.column().classes("lab-setup-sidebar"):
            ui.label("Search settings").classes("text-lg font-semibold")
            ui.label("MAP-Elites · Sequence Pair · Phase 1").classes("lab-accent text-sm")
            with ui.grid(columns=2).classes("w-full gap-3"):
                count=field(ui.number("Max evaluations",value=1000,min=1,precision=0),"Candidate limit, including provisional layouts.")
                seconds=field(ui.number("Time limit (s)",value=60,min=.1),"Search time after preprocessing.")
                seed=field(ui.number("Random seed",value=42,min=0,precision=0),"Controls initial layouts and mutation.")
                batch=field(ui.number("Update interval",value=16,min=1,precision=0),"Candidates per progress update.")
            ui.label("Stops at either budget. Provisional candidates can evolve; functional scoring runs only after critical checks pass.").classes("text-xs lab-muted")
            defaults=read_config()
            with ui.expansion("Trial configuration",icon="tune").classes("w-full border rounded"):
                config_text=ui.textarea("Run-local settings",value=json.dumps(defaults,indent=2)).classes("w-full").props(
                    'outlined input-style="font-family:monospace; min-height:320px; max-height:55vh; overflow-y:auto"')
            seeding_editor(config_text)
            fields={"template":template,"request":request,"evaluations":count,"seconds":seconds,
                    "seed":seed,"batch":batch,"configuration":config_text,"save_results":save_results}
            try:
                stored=await ui.run_javascript("JSON.parse(sessionStorage.getItem('fpg_t02a_setup') || '{}')")
                if isinstance(stored,dict):
                    for key,widget in fields.items():
                        if key in stored and (key!="template" or stored[key] in widget.options):
                            widget.set_value(stored[key])
            except Exception:
                pass
            async def remember():
                values={key:widget.value for key,widget in fields.items()}
                await ui.run_javascript(f"(() => {{ sessionStorage.setItem('fpg_t02a_setup', {json.dumps(json.dumps(values))}); return true; }})()")
            for widget in fields.values():
                widget.on_value_change(remember)
            message=ui.label("").classes("text-red-300 text-sm")
            async def start():
                try:
                    from .worker import start as launch
                    from .config import validate_config
                    from fpg_lab.inputs import FloorPlanRequest
                    req=FloorPlanRequest.model_validate(json.loads(request.value)).model_dump(mode="json")
                    cfg=with_seeding_defaults(json.loads(config_text.value))
                    validate_config(cfg)
                    config_text.set_value(json.dumps(cfg,indent=2))
                    await remember()
                    path=launch(req,cfg,Settings(int(count.value),float(seconds.value),int(seed.value),int(batch.value)),
                                {"template_id":template.value},save_results=bool(save_results.value))
                    ui.navigate.to(f"/experiments/t02a/runs/{path.name}")
                except Exception as exc:
                    message.set_text(str(exc))
            action_button("Start search",role="main",icon="play_arrow",on_click=start).classes("w-full").set_enabled(available)
            async def reset():
                for k,v in {"template":default["id"] if default else None,
                    "request":json.dumps(default["template_data"],indent=2) if default else "{}",
                    "evaluations":1000,"seconds":60,"seed":42,"batch":16,
                    "configuration":json.dumps(defaults,indent=2),"save_results":True}.items():
                    fields[k].set_value(v)
                await remember()
            action_button("Reset setup",role="subtle",on_click=reset).props("dense no-caps").classes("w-full")
            ui.separator()
            ui.label("Recent runs").classes("font-semibold")
            with ui.column().classes("w-full max-h-64 overflow-y-auto gap-1"):
                for path,data in storage.runs()[:30]:
                    with ui.row().classes("w-full items-center justify-between border-b border-gray-700 py-2"):
                        label=data["created_at"][:19].replace("T"," ")
                        if not data["save_results"]:
                            label+=" · Temporary"
                        ui.link(label,f"/experiments/t02a/runs/{path.name}").classes("text-sm")
                        ui.label(f'{data["evaluated"]} evaluated · {data["passing_cells"]} passing cells').classes("text-xs lab-muted")


async def result_page(run_id):
    if not re.fullmatch("[0-9a-f]{32}",run_id):
        shell("T02A · Run not found",back_link="/experiments/t02a")
        return
    path=storage.ROOT/run_id
    try:
        data=storage.read(path)
    except (OSError,ValueError):
        shell("T02A · Run not found",back_link="/experiments/t02a")
        return
    from . import worker
    from .canvas import Canvas, archive_payload, geometry_payload, install
    from .inspection import inspect_sequence,pair_relation
    from .evaluation_inspection import prepared_relations, circulation_items, overlays
    from .evaluation_ui import EvaluationInspector
    from .candidate_selection import ranked_candidates
    from .visuals import progress_figure
    from nicegui import run as nicegui_run
    legacy_passing=[]
    if "passing_candidates" not in data:
        legacy_passing=await nicegui_run.io_bound(storage.passing_index,path,data)
    relations=None
    if data.get("floor"):
        try:
            relations=await nicegui_run.io_bound(prepared_relations,data)
        except Exception:
            # Historical aggregate scores remain available even if current Core
            # cannot reconstruct their original prepared relations.
            pass
    install()
    title="T-02-A · "+run_id[:8]+("" if data["save_results"] else " · Temporary")
    workspace=ResultWorkspace(title,back_link="/experiments/t02a",
        views=("Archive","Parallel","Sequence Pair","Decoded layout","Hint map","Evaluation","Progress"),default="Archive")
    state={"data":data,"selected":None,"record":None,"key":None,"playing":False,
           "sync":False,"room":None,"other":None,"inspection":None,"clock":0.,
           "filter_explicit":False,"choices":{},"relations":relations,"unavailable":False}
    canvases={}
    timelines={}
    timeline_labels={}
    def button(icon,fn,tip):
        return ui.button(icon=icon,on_click=fn).props("flat dense").tooltip(tip)
    def timeline(name):
        with ui.row().classes("t02a-timeline"):
            timeline_labels[name]=ui.label("0 / 0").classes("text-xs tabular-nums")
            slider=ui.slider(min=1,max=max(2,data["evaluated"]),value=1,step=1).props("dense").classes("grow min-w-0")
            timelines[name]=slider
            slider.on_value_change(lambda e:choose(int(e.value)) if e.value==slider.value else None)
    def canvas_view(name,mode,title,description,*,timeline_visible=False):
        with workspace.main(name).classes("t02a-pane"):
            if timeline_visible:
                timeline(name)
            with ui.row().classes("w-full items-center justify-between gap-2"):
                ui.label(title).classes("text-base font-semibold")
                with ui.row().classes("items-center gap-1"):
                    button("remove",lambda:canvases[name].camera("out"),"Zoom out")
                    button("add",lambda:canvases[name].camera("in"),"Zoom in")
                    ui.button("Fit",icon="fit_screen",on_click=lambda:canvases[name].camera("fit")).props("flat dense no-caps").tooltip("Fit canvas")
            with ui.row().classes("w-full items-center justify-between gap-2"):
                if mode!="hints":
                    with ui.row().classes("items-center gap-1"):
                        if mode=="heatmap":
                            ui.element("span").classes("t02a-empty")
                            ui.label("Empty").classes("text-xs lab-muted")
                        ui.label("0").classes("text-xs")
                        ui.element("span").classes("t02a-score-gradient")
                        ui.label("100").classes("text-xs")
                        ui.label("Score").classes("text-xs lab-muted")
                else:
                    ui.label(description).classes("text-xs lab-muted")
                ui.label("Wheel: zoom · drag: pan · click: inspect").classes("text-xs lab-muted")
            canvases[name]=Canvas(mode,select_canvas)
    def select_canvas(args):
        if not isinstance(args,dict):
            return
        if "cell" in args:
            cell=args["cell"]
            dims=state["data"].get("dimensions") or []
            if len(cell)!=len(dims):
                return
            index=0
            for v,n in zip(cell,dims):
                index=index*n+v
            elite=next((r for r in state["data"]["elites"] if r["cell"]==index),None)
            if elite:
                choose(elite["evaluation_id"])
        elif "room" in args:
            state["room"]=args["room"]
            room_select.set_value(args["room"])
            selected_room_text()
            render()
    with workspace.controls:
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Run overview").classes("font-semibold")
            status=ui.label("").classes("text-sm")
        ui.label("Evaluation budget").classes("text-xs lab-muted")
        bar=ui.linear_progress(value=0,show_value=False).classes("w-full")
        budget_text=ui.label("").classes("text-xs tabular-nums")
        ui.label("Time budget").classes("text-xs lab-muted")
        time_bar=ui.linear_progress(value=0,show_value=False,color="info").classes("w-full")
        time_text=ui.label("").classes("text-xs tabular-nums")
        with ui.grid(columns=2).classes("w-full gap-2"):
            def metric(label):
                with ui.column().classes("gap-0 border border-gray-700 rounded p-2 min-w-0"):
                    ui.label(label).classes("text-xs lab-muted")
                    return ui.label("—").classes("text-lg font-semibold tabular-nums")
            best=metric("Best score")
            coverage=metric("Coverage")
            passing=metric("Passing")
            speed_metric=metric("Eval/s")
        summary=ui.label("").classes("text-xs whitespace-pre-line lab-muted")
        stop=action_button("Cancel run",role="danger",on_click=lambda:worker.cancel(path)).props("dense no-caps").classes("w-full")
        ui.separator()
        ui.label("Candidate selection").classes("font-semibold")
        follow=ui.checkbox("Follow best candidate",value=True).props("dense")
        candidate_filter=field(ui.select({"archive":"All archive elites","passing_archive":"Passing archive elites",
            "passing_all":"All passing evaluations"},value="passing_all" if data["passed"] else "archive",label="Candidate list"))
        select=field(ui.select({},label="Ranked candidate",with_input=True))
        with ui.row().classes("w-full items-center justify-between gap-1"):
            previous_rank=button("chevron_left",lambda:step_rank(-1),"Previous ranked candidate")
            rank_label=ui.label("—").classes("text-xs tabular-nums")
            next_rank=button("chevron_right",lambda:step_rank(1),"Next ranked candidate")
        with ui.row().classes("w-full gap-2"):
            action_button("Best",icon="star",role="general",on_click=lambda:jump_best()).props("dense no-caps").classes("grow")
            action_button("Evaluate",icon="open_in_new",role="main",on_click=lambda:workspace.select_view("Evaluation")).props("dense no-caps").classes("grow")
        ui.label("Replay").classes("text-xs font-semibold")
        with ui.row().classes("w-full items-center justify-between gap-0"):
            button("first_page",lambda:choose(1),"First evaluation")
            button("skip_previous",lambda:choose(max(1,(state["selected"] or 1)-1)),"Previous evaluation")
            play=action_button("Play",icon="play_arrow",role="general",on_click=lambda:toggle_play()).props("dense no-caps")
            button("skip_next",lambda:choose(min(state["data"]["evaluated"],(state["selected"] or 0)+1)),"Next evaluation")
            button("last_page",lambda:choose(state["data"]["evaluated"]),"Latest evaluation")
        speed=ui.select({.5:"0.5×",1:"1×",2:"2×",4:"4×",8:"8×"},value=1,label="Replay speed").props("dense outlined").classes("w-full")
        score_detail=ui.column().classes("w-full gap-1")
    canvas_view("Archive","heatmap","Archive heatmap","")
    canvas_view("Parallel","parallel","Parallel coordinates","")
    canvas_view("Decoded layout","hints","Decoded rectangle layout","Orange tint: boundary overflow · amber: potential crossing",timeline_visible=True)
    canvas_view("Hint map","hints","Hint map","Hollow: original center · solid: snapped hint",timeline_visible=True)
    with workspace.main("Sequence Pair"):
        timeline("Sequence Pair")
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Sequence Pair → decoder").classes("text-base font-semibold")
            button("open_in_new",lambda:workspace.select_view("Decoded layout"),"Inspect decoded rectangles")
        seq_content=ui.column().classes("w-full gap-3")
    with workspace.main("Evaluation").classes("t02a-pane"):
        timeline("Evaluation")
        evaluator=EvaluationInspector()
    with workspace.main("Progress"):
        progress_plot=ui.plotly(progress_figure(data)).classes("w-full").style("height:350px")
        progress_detail=ui.column().classes("w-full gap-2")
    with workspace.context("Archive"):
        ui.label("Selected cell").classes("font-semibold text-sm")
        archive_detail=ui.label("").classes("text-sm whitespace-pre-line")
        ui.label("Zoom in to see individual cells; coarse tiles show their maximum score.").classes("text-xs lab-muted")
    with workspace.context("Parallel"):
        isolate=ui.checkbox("Isolate selected line",value=False).props("dense")
        parallel_detail=ui.label("").classes("text-sm whitespace-pre-line")
    with workspace.context("Sequence Pair"):
        ui.label("Pairwise precedence").classes("font-semibold text-sm")
        room_select=field(ui.select({},label="Room A",with_input=True))
        other_select=field(ui.select({},label="Room B",with_input=True))
        pair_detail=ui.label("").classes("text-sm whitespace-pre-line")
        ui.label("Same relative order → horizontal. Reversed order → vertical. Coordinates are accumulated along precedence paths.").classes("text-xs lab-muted")
        room_detail=ui.label("").classes("text-xs whitespace-pre-line")
        parent_button=action_button("Inspect parent",role="general",icon="account_tree",on_click=lambda:choose((state["record"] or {}).get("parent_id"))).props("dense no-caps").classes("w-full")
    with workspace.context("Decoded layout"):
        ui.label("Visible layers").classes("font-semibold text-sm")
        with ui.grid(columns=2).classes("w-full gap-0"):
            layout_grid=ui.checkbox("Grid",value=True).props("dense")
            layout_labels=ui.checkbox("Labels",value=True).props("dense")
            layout_centers=ui.checkbox("Centers",value=False).props("dense")
            layout_contacts=ui.checkbox("Crossings",value=True).props("dense")
        route_select=field(ui.select({},label="Circulation route",with_input=True))
        route_detail=ui.label("").classes("text-sm whitespace-pre-line")
        layout_detail=ui.label("").classes("text-sm whitespace-pre-line")
        layout_room_detail=ui.label("").classes("text-xs whitespace-pre-line")
    with workspace.context("Hint map"):
        ui.label("Visible layers").classes("font-semibold text-sm")
        with ui.grid(columns=2).classes("w-full gap-0"):
            hint_centers=ui.checkbox("Centers",value=True).props("dense")
            hint_snapped=ui.checkbox("Snapped",value=True).props("dense")
            hint_rects=ui.checkbox("Rectangles",value=False).props("dense")
            hint_grid=ui.checkbox("Grid",value=True).props("dense")
            hint_labels=ui.checkbox("Labels",value=True).props("dense")
        snap_detail=ui.label("").classes("text-sm whitespace-pre-line")
        def download():
            r=state["record"]
            if r:
                ui.download(json.dumps(r["hint_map"],indent=2).encode(),f't02a-{r["evaluation_id"]}.json')
        action_button("Export recorded hints",role="general",icon="download",on_click=download).props("dense no-caps").classes("w-full")
    with workspace.context("Evaluation"):
        ui.label("Recorded scores are preserved. Select an evaluator and inspect its contributing measurements.").classes("text-xs lab-muted")
    with workspace.context("Progress"):
        ui.label("Coverage includes provisional and passing cells. Search speed excludes preprocessing.").classes("text-xs lab-muted")
    def render_score(r):
        s=r["scores"]
        score_detail.clear()
        with score_detail:
            with ui.row().classes("w-full items-center justify-between"):
                ui.label(f'Evaluation #{r["evaluation_id"]}').classes("font-semibold text-sm")
                ui.label(r["mutation"].replace("_"," ")).classes("text-xs lab-muted")
            ui.label(f'{s["score"]:.3f} / 100').classes("text-xl font-semibold tabular-nums")
            ui.label("Critical passed" if s["passed"] else "Provisional · critical checks failed").classes("text-xs text-green-300" if s["passed"] else "text-xs text-orange-300")
            for title,key,maximum in (("Critical","critical_score",50),("Functional","functional_score",50)):
                value=s[key]
                with ui.row().classes("w-full justify-between items-center"):
                    ui.label(title).classes("text-xs")
                    ui.label("Skipped" if value is None else f"{value:.2f} / {maximum}").classes("text-xs font-medium")
                if value is not None:
                    ui.linear_progress(value=value/maximum,show_value=False).classes("w-full")
            for key,value in {**s["critical"],**(s.get("functional") or {})}.items():
                with ui.row().classes("w-full justify-between items-center"):
                    ui.label(key.replace("_"," ").title()).classes("text-xs lab-muted")
                    ui.label(f"{100*value:.1f}%").classes("text-xs tabular-nums")
            ui.label(f'Parent: {r["parent_id"] or "random seed"}').classes("text-xs lab-muted")
    def sync_timeline():
        old=state["sync"]
        state["sync"]=True
        try:
            n=state["data"]["evaluated"]
            for name,slider in timelines.items():
                slider._props["max"]=max(2,n)
                slider.set_value(state["selected"] or 1)
                slider.set_enabled(n>1)
                slider.update()
                timeline_labels[name].set_text(f'{state["selected"] or 0:,} / {n:,}')
        finally:
            state["sync"]=old
    def selected_room_text():
        info=state["inspection"]
        if not info:
            return
        a,b=state["room"],state["other"]
        rel=pair_relation(info,a,b)
        pair_detail.set_text((rel["description"].replace("_"," ")+"\n"+
            ("Same order in both sequences" if rel["same_order"] else "Opposite order in the sequences")+
            f'\nConstraint axis: {rel["axis"]}') if rel else "Choose two different rooms.")
        row=next((v for v in info["rows"] if v["id"]==a),None)
        if row:
            def ids(v): return ", ".join(v) or "origin"
            room_detail.set_text(f'{a}\nSize: {row["width"]} × {row["length"]} units\n'
                f'Sequence positions: {row["rank1"]} / {row["rank2"]}\n'
                f'Base: ({row["base_x"]}, {row["base_y"]})\nFinal: ({row["x"]}, {row["y"]})\n'
                f'X limiting predecessors: {ids(row["x_sources"])}\n'
                f'Y limiting predecessors: {ids(row["y_sources"])}')
            layout_room_detail.set_text(f'{a}\nSize: {row["width"]} × {row["length"]} units\nOrigin: ({row["x"]}, {row["y"]})\nArea: {row["area"]} square units')
            slot=next((v for v in state["data"].get("room_slots",[]) if v["room_id"]==a),{})
            limits=slot.get("size")
            if limits:
                room_detail.set_text(room_detail.text + f'\nWidth range: {limits["min_width"]:g}–{limits["max_width"]:g} ({limits["width_axis"]})\nArea range: {limits["min_area"]:g}–{limits["max_area"]:g} square units')
    def render_sequence():
        info=state["inspection"]
        seq_content.clear()
        if not info:
            with seq_content: ui.label("Waiting for recorded candidates").classes("lab-muted")
            return
        rows={r["id"]:r for r in info["rows"]}
        with seq_content:
            with ui.grid(columns=4).classes("w-full gap-2"):
                for label,value in (
                    ("Active rooms",str(len(rows))),
                    ("Hallways",str(info["hallway_count"])),
                    ("Decoded span",f'{info["span"][0]} × {info["span"][1]}'),
                    ("Layout offset",f'{info["offset"][0]}, {info["offset"][1]}')):
                    with ui.column().classes("border border-gray-700 rounded p-2 gap-0"):
                        ui.label(label).classes("text-xs lab-muted")
                        ui.label(value).classes("font-semibold")
            if info["offset_genes"]:
                ui.label("Normalized offset genes: "+", ".join(f"{v:.3f}" for v in info["offset_genes"])).classes("text-xs lab-muted")
            for i,seq in enumerate((info["first"],info["second"]),1):
                ui.label(f"Sequence {i}").classes("font-semibold text-sm")
                with ui.row().classes("w-full gap-1 flex-wrap"):
                    for rank,rid in enumerate(seq,1):
                        color=ROOM_COLORS.get(rows[rid]["type"],"#aaa")
                        btn=ui.button(f"{rank} · {rid.replace('_',' ')}",on_click=lambda rid=rid:room_select.set_value(rid)).props("outline dense no-caps").style(f"color:{color}")
                        btn.tooltip(f"{rows[rid]['width']} × {rows[rid]['length']} units")
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Decoded room values").classes("font-semibold")
                ui.label("Base position + layout offset = final position").classes("text-xs lab-muted")
            columns=[{"name":k,"label":v,"field":k,"align":"left"} for k,v in (
                ("id","Room"),("ranks","Ranks 1 / 2"),("size","Width × length"),("area","Area (u²)"),
                ("base","Base X,Y"),("final","Final X,Y"),("change","Parent change"))]
            table_rows=[{"id":r["id"],"ranks":f'{r["rank1"]} / {r["rank2"]}',
                "size":f'{r["width"]} × {r["length"]}',"area":r["area"],
                "base":f'{r["base_x"]}, {r["base_y"]}',"final":f'{r["x"]}, {r["y"]}',
                "change":", ".join(k for k,v in (("added",r["added"]),("size",r["size_change"]),
                    ("position",r["position_change"])) if v) or "—"} for r in info["rows"]]
            ui.table(columns=columns,rows=table_rows,row_key="id",pagination={"rowsPerPage":0}).props("dense flat").classes("w-full")
            ui.label("Mutation and parent comparison").classes("font-semibold")
            if info["parent_id"]:
                ui.label(f'Parent #{info["parent_id"]} · {info["mutation"].replace("_"," ")} · '
                    f'Sequence 1 {"changed" if info["first_changed"] else "unchanged"} · '
                    f'Sequence 2 {"changed" if info["second_changed"] else "unchanged"}').classes("text-sm")
                if info["added"] or info["removed"]:
                    ui.label("Added: "+(", ".join(info["added"]) or "—")+" · Removed: "+(", ".join(info["removed"]) or "—")).classes("text-sm")
            else:
                ui.label("Random initial/exploration candidate; no parent.").classes("text-sm lab-muted")
    def mark_unavailable():
        if state["unavailable"]:
            return
        state.update(unavailable=True,playing=False)
        play.set_text("Play")
        stop.set_visibility(False)
        status.set_text("Run unavailable")
        ui.notify("This run is no longer available. Return to experiment setup.",type="warning")

    def inspect(number):
        d=state["data"]
        if state["unavailable"] or not number or not 1<=number<=len(d["offsets"]):
            return
        if number==state["selected"]:
            return
        try:
            r=storage.observation(path,d["offsets"][number-1])
            parent_id=r.get("parent_id")
            parent=storage.observation(path,d["offsets"][parent_id-1]) if parent_id and 1<=parent_id<=len(d["offsets"]) else None
        except FileNotFoundError:
            mark_unavailable()
            return
        info=inspect_sequence(r,parent)
        state.update(selected=number,record=r,inspection=info,sync=True)
        try:
            options={v:v.replace("_"," ") for v in info["first"]}
            state["room"]=state["room"] if state["room"] in options else info["first"][0]
            state["other"]=state["other"] if state["other"] in options and state["other"]!=state["room"] else next((v for v in options if v!=state["room"]),None)
            room_select.set_options(options,value=state["room"])
            other_select.set_options(options,value=state["other"])
            parent_button.set_enabled(parent is not None)
            select.set_value(number if number in state["choices"] else None)
            update_rank()
            routes=(r["scores"].get("circulation") or {}).get("routes",[])
            route_options={i:f'{v["source"]} → {v["target"]}'+("" if v["reachable"] else " · unreachable") for i,v in enumerate(routes)}
            if routes:
                route_options={-1:"All entrance routes",-2:"All evaluated routes",**route_options}
            route_select.set_options(route_options,value=-1 if routes else None)
            sync_timeline()
        finally:
            state["sync"]=False
        render_score(r)
        desc="\n".join(f'{a["label"]}: {v:.3f}' if a["applicable"] else f'{a["label"]}: N/A' for a,v in zip(d["axes"],r["measures"]))
        archive_detail.set_text(f'Cell {r["cell"]} · {r["outcome"]}\n'+desc)
        parallel_detail.set_text(desc)
        p=r["snapping"]
        snap_detail.set_text(f'Mean snap: {sum(v["distance"] for v in p)/len(p):.2f} units\n'
            f'Maximum: {max(v["distance"] for v in p):.2f} units\n'
            f'Collision repairs: {sum(v["collision_repaired"] for v in p)}\n'
            +"\n".join(f'{v["room_id"]}: {v["distance"]:.2f}' for v in p))
        selected_room_text()
    def update_rank():
        ids=list(state["choices"])
        selected=state["selected"]
        rank=ids.index(selected) if selected in ids else -1
        rank_label.set_text(f'{rank+1} / {len(ids)}' if rank>=0 else f'— / {len(ids)}')
        previous_rank.set_enabled(bool(ids) and rank!=0)
        next_rank.set_enabled(bool(ids) and rank<len(ids)-1)

    def update_choices():
        d=state["data"]
        old=state["sync"]
        state["sync"]=True
        try:
            if not state["filter_explicit"]:
                candidate_filter.set_value("passing_all" if d["passed"] else "archive")
            rows=ranked_candidates(d,candidate_filter.value,legacy_passing)
            retained={e["evaluation_id"] for e in d["elites"]}
            choices={r["evaluation_id"]:f'#{r["evaluation_id"]} · {r["score"]:.3f} · '+
                     ("pass" if r["passed"] else "provisional")+
                     (" · elite" if r["evaluation_id"] in retained else "")
                     for r in rows}
            state["choices"]=choices
            select.set_options(choices,value=state["selected"] if state["selected"] in choices else None)
            update_rank()
        finally:
            state["sync"]=old

    def choose(number):
        if state["sync"] or not number or int(number)==state["selected"]:
            return
        follow.set_value(False)
        state["playing"]=False
        play.set_text("Play")
        inspect(int(number))
        render()

    def step_rank(delta):
        ids=list(state["choices"])
        if not ids:
            return
        rank=ids.index(state["selected"]) if state["selected"] in ids else -1
        target=0 if rank<0 else max(0,min(len(ids)-1,rank+delta))
        choose(ids[target])

    def jump_best():
        elites=state["data"]["elites"]
        if elites:
            state["playing"]=False
            play.set_text("Play")
            follow.set_value(True)
            inspect(elites[0]["evaluation_id"])
            render()
    def toggle_play():
        if state["unavailable"]:
            return
        state["playing"]=not state["playing"]
        state["clock"]=0.
        follow.set_value(False)
        if state["playing"] and state["selected"]==state["data"]["evaluated"]:
            inspect(1)
            render()
        play.set_text("Pause" if state["playing"] else "Play")
    def tick():
        if not state["playing"]:
            return
        state["clock"]+=float(speed.value)*.25
        if state["clock"]<.35:
            return
        steps=max(1,int(state["clock"]/.35))
        state["clock"]-=steps*.35
        n=min(state["data"]["evaluated"],(state["selected"] or 0)+steps)
        inspect(n)
        render()
        if n>=state["data"]["evaluated"]:
            state["playing"]=False
            play.set_text("Play")
    def render():
        d,r=state["data"],state["record"]
        view=workspace.active_view
        if view in ("Archive","Parallel"):
            canvases[view].send(archive_payload(d,state["selected"],isolate=view=="Parallel" and isolate.value))
        elif view=="Sequence Pair":
            render_sequence()
            selected_room_text()
        elif view=="Decoded layout":
            routes=((r or {}).get("scores",{}).get("circulation") or {}).get("routes",[])
            idx=route_select.value if isinstance(route_select.value,int) else None
            route=routes[idx] if idx is not None and 0<=idx<len(routes) else None
            route_overlay={}
            if r and routes and idx in (-1,-2):
                from .geometry import Rectangle
                rooms={v["room_id"]:Rectangle(**v) for v in r["rectangles"]}
                circ=r["scores"]["circulation"]
                group="entrance access" if idx==-1 else "all"
                items=circulation_items(circ,rooms,group)
                route_overlay=overlays(items)
                route_detail.set_text(f'{sum(v["value"]!="Unreachable" for v in items)}/{len(items)} reachable\nGreen: paths · dashed red: unreachable endpoints')
            else:
                route_detail.set_text((" → ".join(route["rooms"])+f'\nDistance: {route["distance"]:.1f} units\nCost: {route["cost"]:.1f}') if route and route["reachable"] else "Unreachable · dashed link is not a path" if route else "Not evaluated")
                if route and not route["reachable"]:
                    from .geometry import Rectangle
                    rooms={v["room_id"]:Rectangle(**v) for v in r["rectangles"]}
                    items=circulation_items({"routes":[route]},rooms,"all")
                    route_overlay=overlays(items)
            if r:
                fw,fh=d["floor"]["width"],d["floor"]["length"]
                overflow_x=max(0,max(v["x"]+v["width"] for v in r["rectangles"])-fw)
                overflow_y=max(0,max(v["y"]+v["length"] for v in r["rectangles"])-fh)
                layout_detail.set_text(f"Right overflow: {overflow_x:g} units\nRear overflow: {overflow_y:g} units")
            canvases[view].send(geometry_payload(d,r,grid=layout_grid.value,labels=layout_labels.value,
                centers=layout_centers.value,contacts=layout_contacts.value,route_index=idx,room=state["room"],other=state["other"],overlays=route_overlay))
        elif view=="Hint map":
            canvases[view].send(geometry_payload(d,r,rectangles=hint_rects.value,centers=hint_centers.value,
                snapped=hint_snapped.value,grid=hint_grid.value,labels=hint_labels.value,contacts=False))
        elif view=="Evaluation":
            evaluator.show(d,r,state["relations"])
        else:
            progress_plot.figure=progress_figure(d)
            progress_plot.update()
            progress_detail.clear()
            with progress_detail:
                with ui.grid(columns=2).classes("w-full gap-3"):
                    for title,values in (("Candidate lifecycle",d["lifecycle"]),("Recorded stage times",d["stage_timings"])):
                        with ui.column().classes("border border-gray-700 rounded p-3 gap-2"):
                            ui.label(title).classes("font-semibold")
                            for k,v in values.items():
                                with ui.row().classes("w-full justify-between"):
                                    ui.label(k.replace("_"," ").title()).classes("text-sm lab-muted")
                                    ui.label(f"{v:.3f} s" if isinstance(v,float) else str(v)).classes("text-sm tabular-nums")
    def set_pair(which,value):
        if state["sync"]:
            return
        state[which]=value
        selected_room_text()
        if workspace.active_view=="Decoded layout":
            render()
    room_select.on_value_change(lambda e:set_pair("room",e.value))
    other_select.on_value_change(lambda e:set_pair("other",e.value))
    select.on_value_change(lambda e:choose(e.value) if e.value==select.value else None)
    def change_candidate_filter(e):
        if state["sync"] or e.value!=candidate_filter.value:
            return
        state["filter_explicit"]=True
        update_choices()
        if state["choices"] and state["selected"] not in state["choices"]:
            choose(next(iter(state["choices"])))
    candidate_filter.on_value_change(change_candidate_filter)
    for widget in (isolate,layout_grid,layout_labels,layout_centers,layout_contacts,route_select,
                   hint_centers,hint_snapped,hint_rects,hint_grid,hint_labels):
        widget.on_value_change(lambda _:render() if not state["sync"] else None)
    def follow_changed(e):
        if not state["sync"] and e.value and state["data"]["elites"]:
            state["playing"]=False
            play.set_text("Play")
            inspect(state["data"]["elites"][0]["evaluation_id"])
            render()
    follow.on_value_change(follow_changed)
    def refresh(force=False):
        if state["unavailable"]:
            return
        try:
            d=storage.read(path)
            state["data"]=d
            key=(d["evaluated"],d["status"])
            if key==state["key"] and not force:
                return
            state["key"]=key
            running=d["status"]=="running" and worker.active(path)
            status.set_text((d["status"] if d["status"]!="running" or running else "interrupted").capitalize())
            stop.set_visibility(running)
            limit=d["settings"]["evaluations"]
            elapsed=d["elapsed"]
            seconds=d["settings"]["seconds"]
            bar.set_value(min(1,d["evaluated"]/limit))
            budget_text.set_text(f'{d["evaluated"]:,} / {limit:,}')
            time_bar.set_value(min(1,elapsed/seconds))
            time_text.set_text(f'{elapsed:.2f} / {seconds:g} s')
            best.set_text(f'{d["best_score"]:.2f}' if d["best_score"] is not None else "—")
            coverage.set_text(f'{d["coverage"]:.1%}')
            passing.set_text(f'{d["passed"]:,}')
            speed_metric.set_text(f'{d["evaluated"]/elapsed:.1f}' if elapsed else "—")
            summary.set_text(f'{len(d["elites"]):,} / {d["capacity"]:,} cells · {d["passing_cells"]} passing\n'
                f'Provisional: {d["provisional"]:,} · {d.get("stop_reason") or d["stage"]}'
                +(f'\n{d["error"]}' if d["error"] else ""))
            if "room_relations" in d:
                state["relations"]=(d["room_relations"],"Recorded prepared relationships")
            update_choices()
            if follow.value and d["elites"]:
                inspect(d["elites"][0]["evaluation_id"])
            elif state["selected"] is None and d["evaluated"]:
                inspect(1)
            sync_timeline()
            render()
        except FileNotFoundError:
            mark_unavailable()
        except (OSError,ValueError,KeyError,IndexError) as exc:
            ui.notify(str(exc),type="negative")
    workspace.on_view_change=lambda _:render()
    ui.timer(.25,tick)
    ui.timer(1.,refresh)
    refresh(True)
