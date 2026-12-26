"""Evaluator-by-evaluator inspection of a selected saved T02A candidate."""
from nicegui import ui

from .canvas import Canvas, geometry_payload
from .evaluation_inspection import METHODS, ROUTE_FILTERS, evaluate_view, overlays


class EvaluationInspector:
    def __init__(self):
        self.data=None
        self.record=None
        self.relations=None
        self.details=None
        self.sync=False
        self.last_key=None
        with ui.row().classes("w-full items-center justify-between gap-2"):
            with ui.row().classes("items-center gap-2 grow min-w-0"):
                self.method=ui.select(METHODS,value="circulation",label="Evaluator").props("dense outlined").classes("w-64")
                self.route_filter=ui.select(ROUTE_FILTERS,value="entrance access",label="Route group").props("dense outlined").classes("w-52")
            with ui.row().classes("items-center gap-1"):
                ui.button(icon="remove",on_click=lambda:self.canvas.camera("out")).props("flat dense").tooltip("Zoom out")
                ui.button(icon="add",on_click=lambda:self.canvas.camera("in")).props("flat dense").tooltip("Zoom in")
                ui.button("Fit",icon="fit_screen",on_click=lambda:self.canvas.camera("fit")).props("flat dense no-caps")
        self.caption=ui.label("Select an evaluator to inspect its recorded result.").classes("text-xs lab-muted w-full")
        with ui.element("div").classes("t02a-eval-split"):
            self.canvas=Canvas("hints",self.pick_room)
            with ui.column().classes("t02a-eval-panel gap-2"):
                self.heading=ui.label("No evaluation selected").classes("font-semibold")
                self.score=ui.label("—").classes("text-lg font-semibold tabular-nums")
                self.summary=ui.column().classes("w-full gap-1")
                self.selection=ui.select({},label="Inspect measurement",with_input=True).props("dense outlined").classes("w-full")
                self.selection_detail=ui.label("").classes("text-xs whitespace-pre-line w-full")
                self.table=ui.table(columns=[
                    {"name":"name","label":"Measurement","field":"name","align":"left"},
                    {"name":"value","label":"Result","field":"value","align":"right"}],
                    rows=[],row_key="key",pagination={"rowsPerPage":0}).props("dense flat wrap-cells").classes("w-full")
                self.table.on("rowClick", self.pick_row, js_handler="(_, row) => emit(row.key)")
        self.method.on_value_change(lambda _:self.change_method())
        self.route_filter.on_value_change(lambda _:self.change_method())
        self.selection.on_value_change(lambda _:self.draw() if not self.sync else None)

    def show(self,data,record,relations):
        self.data,self.record,self.relations=data,record,relations
        key=(record["evaluation_id"] if record else None,self.method.value,self.route_filter.value,relations is not None)
        if key!=self.last_key:
            self.rebuild()
        else:
            self.draw()

    def change_method(self):
        if self.data is not None and not self.sync:
            self.rebuild()

    def pick_room(self,args):
        if not self.details or not isinstance(args,dict) or "room" not in args:
            return
        room=args["room"]
        match=next((i for i in self.details["items"] if i["room"]==room or i["other"]==room),None)
        if match:
            self.selection.set_value(match["key"])

    def pick_row(self,event):
        key=event.args
        if isinstance(key,str) and key in self.selection.options:
            self.selection.set_value(key)

    def rebuild(self):
        method=self.method.value
        self.last_key=(self.record["evaluation_id"] if self.record else None,method,self.route_filter.value,self.relations is not None)
        self.route_filter.set_visibility(method=="circulation")
        self.details=evaluate_view(self.data,self.record,method,self.route_filter.value,self.relations)
        d=self.details
        self.summary.clear()
        if d is None:
            self.heading.set_text("No evaluation selected")
            self.score.set_text("—")
            self.caption.set_text("Waiting for recorded candidates.")
            items=[]
        else:
            self.heading.set_text(d["title"])
            score=d["score"]
            self.score.set_text("Skipped" if score is None else
                f'{100*score:.2f}% · {score*d["maximum"]:.2f} / {d["maximum"]:.2f} points')
            self.caption.set_text(d["note"])
            items=d["items"]
            with self.summary:
                ui.label(f'{d["category"].title()} evaluator · recorded score').classes("text-xs lab-muted")
                for name,value,weight in d["components"]:
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(name+(f" · weight {weight:g}" if weight is not None else "")).classes("text-xs lab-muted")
                        ui.label(f'{100*value:.1f}%').classes("text-xs tabular-nums")
                    ui.linear_progress(value=value,show_value=False).classes("w-full")
                for text in d["extra"]:
                    ui.label(text).classes("text-xs whitespace-pre-line")
        self.sync=True
        try:
            options={"*":"All measurements",**{i["key"]:i["name"]+" · "+i["value"] for i in items}}
            preferred="*" if method in ("boundary","exterior","circulation","spatial_distribution") else (items[0]["key"] if items else "*")
            # Keep a stable individual room/route selection across candidates
            # when its key is still present and method/filter have not changed.
            old=self.selection.value
            selected=old if self.selection.options and old in options and method==self._previous_method and self.route_filter.value==self._previous_filter else preferred
            self.selection.set_options(options,value=selected)
            self.selection.set_enabled(bool(items))
            self.table.rows=[{"key":i["key"],"name":i["name"],"value":i["value"]} for i in items]
            self.table.update()
        finally:
            self.sync=False
        self._previous_method=method
        self._previous_filter=self.route_filter.value
        self.draw()

    _previous_method=None
    _previous_filter=None

    def draw(self):
        if self.data is None:
            return
        items=self.details["items"] if self.details else []
        chosen=next((i for i in items if i["key"]==self.selection.value),None)
        visible=[chosen] if chosen else items
        if chosen:
            self.selection_detail.set_text(chosen["detail"])
        elif items:
            self.selection_detail.set_text(f"{len(items)} measurements · select one to see its detailed calculation.")
        else:
            self.selection_detail.set_text("No measurements available.")
        self.canvas.send(geometry_payload(self.data,self.record,contacts=self.method.value in ("circulation","relationships"),
            room=chosen["room"] if chosen else None,other=chosen["other"] if chosen else None,
            overlays=overlays(visible)))
