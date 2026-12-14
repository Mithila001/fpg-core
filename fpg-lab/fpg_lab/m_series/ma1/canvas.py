"""M-A-1-local result canvas (legacy runs remain viewable)."""

import json

from nicegui import ui

from fpg_lab.visualization.figures import ROOM_COLORS

from .openings import OPENING_STYLE, opening_category


def install():
    ui.add_head_html("<script>" + _SCRIPT + "</script>")
    ui.add_css("""
            .ma1-workspace {
                display: grid; grid-template-columns: minmax(280px, 330px) minmax(0, 1fr);
                width: 100%; gap: 12px; align-items: stretch;
            }
            .ma1-canvas-panel { min-width: 0; display: flex; flex-direction: column; }
            .q-page:has(.ma1-setup-root) { height: 0; }
            .ma1-setup-root {
                height: 100%; min-height: 0; display: flex; flex-direction: column;
                width: 100%; max-width: none !important; overflow: hidden;
            }
            .ma1-setup-root > .nicegui-row { flex-shrink: 0; }
            .ma1-setup-root > .ma1-workspace { flex: 1 1 0; min-height: 0; }
            .ma1-setup-root .lab-setup-sidebar {
                min-height: 0; overflow-y: auto; flex-wrap: nowrap;
            }
            .ma1-setup-root .ma1-canvas-panel { min-height: 0; flex-wrap: nowrap; overflow: hidden; }
            .ma1-requirements-toolbar {
                width: 100%; display: grid; align-items: center; gap: 10px;
                grid-template-columns: minmax(max-content, 1fr) minmax(180px, 380px) minmax(max-content, 1fr);
                flex-shrink: 0;
            }
            .ma1-preset-actions { flex-wrap: nowrap; }
            .ma1-request-editor { width: 100%; flex: 1 1 0; min-height: 180px; overflow: hidden; }
            .ma1-preview { flex: 0 0 auto; max-height: 28%; overflow-y: auto; }
            @media (max-width: 1350px) {
                .ma1-requirements-toolbar {
                    display: flex; flex-wrap: wrap; justify-content: space-between;
                }
                .ma1-requirements-toolbar > .q-select { flex: 1 1 180px; max-width: 380px; }
                .ma1-preset-actions { flex-wrap: wrap; }
            }
            @media (max-width: 850px), (max-height: 680px) {
                .q-page:has(.ma1-setup-root), .ma1-setup-root { height: auto; overflow: visible; }
                .ma1-setup-root > .ma1-workspace { flex: none; }
                .ma1-setup-root .lab-setup-sidebar, .ma1-setup-root .ma1-canvas-panel { overflow: visible; }
                .ma1-request-editor { flex: none; height: max(360px, 60dvh); }
                .ma1-preview { max-height: none; }
            }
            .ma1-canvas-shell {
                position: relative; width: 100%; flex: 1 1 0;
                min-height: clamp(400px, 65dvh, 850px);
                background: #191b20; border: 1px solid #414a57;
                border-radius: 5px; overflow: hidden;
            }
            .ma1-result-pane { height: 100%; min-height: 0; flex-wrap: nowrap; }
            .ma1-result-pane .ma1-canvas-shell { min-height: 240px; }
            .ma1-result-pane > .nicegui-row { flex-shrink: 0; }
            .ma1-evaluation-context { gap: 12px; }
            .ma1-evaluation-selector.q-option-group {
                display: flex; flex-direction: column; gap: 3px;
            }
            .ma1-evaluation-selector.q-option-group > div { margin-left: 0; }
            .ma1-evaluation-selector .q-radio {
                width: 100%; min-height: 32px; padding: 3px 7px;
                border: 1px solid transparent; border-radius: 4px;
            }
            .ma1-evaluation-selector .q-radio__label {
                flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere;
                font-size: 13px; font-variant-numeric: tabular-nums;
            }
            .ma1-evaluation-selector .q-radio:hover { background: #ffffff08; }
            .ma1-evaluation-selector .q-radio[aria-checked="true"] {
                background: #75beff12; border-color: #75beff40;
            }
            .ma1-evaluation-context .q-expansion-item {
                border-radius: 4px; min-width: 0;
            }
            .ma1-evaluation-context .q-expansion-item__content > .nicegui-row {
                padding: 3px 6px;
            }
            .ma1-evaluation-opening-toggle[aria-pressed="true"] {
                background: #75beff16;
            }
            .ma1-hint-canvas {
                position: absolute; inset: 0; width: 100%; height: 100%;
                display: block; touch-action: none; cursor: grab; outline: none;
            }
            .ma1-hint-canvas:focus-visible { outline: 2px solid #75beff; outline-offset: -2px; }
            .ma1-canvas-hud {
                position: absolute; bottom: 8px; left: 8px; right: 8px;
                width: fit-content; max-width: calc(100% - 16px); pointer-events: none;
                background: #191b20ed; color: #c7d1df; font-size: 12px;
                padding: 5px 8px; border-radius: 4px;
            }
            @media (max-width: 850px) {
                .ma1-workspace { grid-template-columns: 1fr; }
                .ma1-canvas-shell { min-height: 400px; }
            }
    """)


class HintCanvas:
    def __init__(self, on_change=None):
        label = (
            "Hint map editor. Select a room and use arrow keys to move it; "
            "wheel zoom; drag the background to pan; Home fits the floor."
            if on_change is not None else
            "Floor plan. Drag or use arrow keys to pan; wheel to zoom; Home fits the floor."
        )
        with ui.element("div").classes("ma1-canvas-shell"):
            self.canvas = ui.element("canvas").classes("ma1-hint-canvas").props(
                f'tabindex=0 aria-label="{label}"'
            )
            self.hud = ui.label().classes("ma1-canvas-hud")
        self.event_name = f"ma1_edit_{self.canvas.id}"
        if on_change is not None:
            ui.on(self.event_name, lambda event: on_change(event.args))

    def _call(self, method, *args):
        parameters = ",".join(json.dumps(arg, allow_nan=False) for arg in args)
        ui.run_javascript(
            f"window.ma1HintEditor.{method}(getHtmlElement({self.canvas.id})"
            + (f",{parameters}" if parameters else "")
            + ")"
        )

    def show(self, document, token, message="Select or import a hint map"):
        data = {"token": token, "message": message, "points": []}
        if document is not None:
            candidate = document["candidate"]
            spec = document["specification"]
            data.update(
                floor=spec["floor"],
                grid=candidate["grid"],
                units=document["project_units_per_meter"],
                points=[
                    {
                        "room": point["room_id"],
                        "label": point["room_id"].replace("_", " ").title(),
                        "color": ROOM_COLORS.get(point["room_type"], "#b0b0b0"),
                        "x": point["x"],
                        "y": point["y"],
                    }
                    for point in candidate["points"]
                ],
            )
        self._receive(data)

    def _receive(self, data):
        ui.run_javascript(
            f"window.ma1HintEditor.receive(getHtmlElement({self.canvas.id}),"
            f"getHtmlElement({self.hud.id}),{json.dumps(self.event_name)},"
            f"{json.dumps(data, allow_nan=False)})"
        )

    def camera(self, action):
        self._call("camera", action)

    def select_room(self, room):
        self._call("selectRoom", room)

    def nudge(self, dx, dy):
        self._call("nudge", dx, dy)

    def lock(self, locked):
        self._call("lock", locked)


def result_payload(plan, document, case_name, scoring_details, message):
    """Keep actual polygon geometry, including post-processing recess diagnostics."""
    data = {"result": True, "case": case_name, "message": message, "points": []}
    if not plan:
        return data

    def polygon(value):
        return [[p["x"], p["y"]] for p in (value or {}).get("points", [])]

    boundary = polygon(plan.get("boundary"))
    specification = (document or {}).get("specification", {})
    floor = specification.get("floor")
    if not floor and boundary:
        floor = {"width": max(p[0] for p in boundary), "length": max(p[1] for p in boundary)}
    if not floor or not floor["width"] or not floor["length"]:
        return data
    width, length = floor["width"], floor["length"]
    rooms = []
    for room in plan.get("rooms", []):
        ring = polygon(room.get("boundary"))
        if len(ring) < 3:
            continue
        rooms.append({
            "id": room["id"],
            "label": room.get("name") or str(room["id"]),
            "color": ROOM_COLORS.get(room.get("room_type"), "#b0b0b0"),
            "ring": ring,
        })
    overlays = []
    payload = next(
        (item.get("visualization_payload")
         for item in scoring_details.get("evaluator_results", [])
         if item.get("evaluator_key") == "inward_recess"),
        None,
    )
    for i, recess in enumerate((payload or {}).get("recesses", []), start=1):
        region = recess["region"]
        overlays.append({
            "ring": recess["entrance"],
            "color": "#dcdcaa",
            "dashed": True,
            "label": f"Recess {i} entrance",
            "detail": f"Width {region['width']:.3g} u",
        })
        for index, section in enumerate((region, *recess["sections"])):
            codes = section["violation_codes"]
            if index and not codes:
                continue
            detail = (
                f"Depth {section['depth']:.3g} u · width {section['width']:.3g} u · "
                f"ratio {section['depth_to_width_ratio']:.3g}"
            )
            if codes:
                detail += " · " + ", ".join(
                    code.removeprefix("INWARD_RECESS_").replace("_", " ").capitalize()
                    for code in codes
                )
            for rings in section["polygons"]:
                for ring in rings:
                    overlays.append({
                        "ring": ring,
                        "color": "#f38ba8" if codes else "#dcdcaa",
                        "dashed": False,
                        "label": f"Recess {i}" + (f" · Section {index}" if index else ""),
                        "detail": detail,
                    })
    boundary = boundary or [[0, 0], [width, 0], [width, length], [0, length]]
    all_points = boundary + [point for room in rooms for point in room["ring"]]
    all_points += [point for overlay in overlays for point in overlay["ring"]]
    room_index = {room["id"]: room for room in plan.get("rooms", [])}
    data.update(
        floor={"width": width, "length": length},
        boundary=boundary,
        bounds=[
            min(0, *(p[0] for p in all_points)),
            min(0, *(p[1] for p in all_points)),
            max(width, *(p[0] for p in all_points)),
            max(length, *(p[1] for p in all_points)),
        ],
        grid=((document or {}).get("candidate") or {}).get("grid"),
        units=(document or {}).get("project_units_per_meter"),
        rooms=rooms,
        overlays=overlays,
        openings=[
            {
                "ring": [[opening["start"]["x"], opening["start"]["y"]],
                         [opening["end"]["x"], opening["end"]["y"]]],
                "color": OPENING_STYLE[opening_category(opening, room_index)][1],
                "category": opening_category(opening, room_index),
                "id": str(opening["id"]),
                "label": OPENING_STYLE[opening_category(opening, room_index)][0],
                "rooms": " / ".join(
                    room_index.get(room_id, {}).get("name", str(room_id))
                    for room_id in opening.get("connected_room_ids", ())
                ),
            }
            for opening in plan.get("openings", [])
        ],
    )
    return data


# Diagnostic colors are separate from the ordinary room-type palette.
FLEXIBILITY_COLORS = {
    "Low": "#c47a85",
    "Moderate": "#c6a15c",
    "High": "#65b389",
    "Disabled": "#87909b",
    "At limit": "#87909b",
    "No data": "#687480",
}


def flexibility_level(info):
    if info is None:
        return "No data"
    if not info.get("eligible"):
        if info.get("reason") == "room type disabled":
            return "Disabled"
        if info.get("reason"):
            return "No data"
        return "At limit"
    score = round(float(info.get("score", 0)) * 100)
    return "Low" if score < 25 else "Moderate" if score < 60 else "High"


def flexibility_label(info):
    level = flexibility_level(info)
    if level in ("Low", "Moderate", "High"):
        return f"{level} · {info['score'] * 100:.0f}/100"
    return level


def format_area(area, units=10):
    """Convert square project units to square metres."""
    return f"{area / (units * units):.2f} m²"


class ResultCanvas(HintCanvas):
    def show_plan(self, plan, document, case_name, scoring_details, *, message):
        self._receive(result_payload(plan, document, case_name, scoring_details, message))

    def show_openings(self, plan, document, case_name, *, message):
        payload = result_payload(plan, document, case_name, {}, message)
        payload["opening_mode"] = True
        self._receive(payload)

    def show_evaluation(self, plan, document, case_name, *, overlays=(), heatmap=None,
                        coverage=None, message=""):
        payload = result_payload(plan, document, case_name, {}, message)
        if plan:
            payload["opening_mode"] = True
            payload["overlays"] = list(overlays)
            payload["heatmap"] = heatmap
            for room in payload.get("rooms", []):
                info = (coverage or {}).get(room["id"])
                if info is not None:
                    ratio = min(1.0, max(0.0, info["coverage_ratio"]))
                    transit = info["private_transit_ratio"]
                    room["color"] = "#e57385" if transit > 0 else (
                        "#e8ad60" if ratio >= .5 else "#78a9b8" if ratio >= .2 else "#8793a2"
                    )
                    room["evaluation_detail"] = (
                        f"Traffic coverage {ratio:.1%} · Private transit {transit:.1%}"
                    )
        self._receive(payload)

    def select_opening(self, opening_id):
        self._call("selectOpening", opening_id)

    def show_repair(self, plan, document, case_name, overlays, flexibility, *,
                    show_flexibility=False):
        payload = result_payload(plan, document, case_name, {}, "No floor plan available")
        if plan:
            payload["overlays"] = overlays
            if show_flexibility:
                units = payload.get("units") or 10
                for room in payload.get("rooms", []):
                    info = flexibility.get(room["id"])
                    room["color"] = FLEXIBILITY_COLORS[flexibility_level(info)]
                    room["flexibility_label"] = flexibility_label(info)
                    if info is not None and "area_headroom" in info:
                        room["flexibility_detail"] = (
                            "Remaining area allowance "
                            + format_area(info["area_headroom"], units)
                        )
        self._receive(payload)

    def set_layer(self, name, visible):
        self._call("setLayer", name, visible)


_SCRIPT = r"""
(() => {
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const nearest = (values, v) => values.reduce((a,b) => Math.abs(b-v)<Math.abs(a-v) ? b : a);
  const selected = s => s.data.points.find(p => p.room === s.room);
  const screen = (s, x, y) => [s.ox+x*s.scale, s.oy-y*s.scale];
  const world = (s, x, y) => [(x-s.ox)/s.scale, (s.oy-y)/s.scale];
  const local = (s, e) => {
    const r = s.canvas.getBoundingClientRect();
    return [e.clientX-r.left, e.clientY-r.top];
  };
  function schedule(s) {
    if (!s.frame) s.frame=requestAnimationFrame(() => {s.frame=0;draw(s);});
  }
  const extent = s => s.data.bounds || [0,0,s.data.floor.width,s.data.floor.length];
  function fit(s) {
    if (!s.data.floor || !s.w || !s.h) {schedule(s);return;}
    const [minX,minY,maxX,maxY]=extent(s);
    const width=maxX-minX,length=maxY-minY;
    s.fit=Math.max(.001, Math.min(Math.max(1,s.w-112)/width, Math.max(1,s.h-104)/length));
    s.scale=s.fit;
    s.ox=s.w/2-(minX+maxX)/2*s.scale;
    s.oy=s.h/2+(minY+maxY)/2*s.scale;
    schedule(s);
  }
  function contain(s) {
    if (!s.data.floor) return;
    const [minX,minY,maxX,maxY]=extent(s);
    const margin=40;
    s.ox=clamp(s.ox, margin-maxX*s.scale, Math.max(margin,s.w-margin)-minX*s.scale);
    s.oy=clamp(s.oy, margin+minY*s.scale, Math.max(margin,s.h-margin)+maxY*s.scale);
  }
  function zoom(s, x, y, factor) {
    if (!s.data.floor || s.drag) return;
    const [wx,wy]=world(s,x,y);
    s.scale=clamp(s.scale*factor,s.fit*.65,s.fit*12);
    s.ox=x-wx*s.scale;s.oy=y+wy*s.scale;
    contain(s);schedule(s);
  }
  function resize(s) {
    const r=s.canvas.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const oldCenter=s.w && s.h && s.data.floor ? world(s,s.w/2,s.h/2) : null;
    const oldRatio=s.scale/s.fit;
    s.w=r.width;s.h=r.height;
    const dpr=Math.min(window.devicePixelRatio||1,2);
    s.canvas.width=Math.round(r.width*dpr);s.canvas.height=Math.round(r.height*dpr);
    s.ctx.setTransform(dpr,0,0,dpr,0,0);
    fit(s);
    if (oldCenter && s.data.floor) {
      s.scale=s.fit*oldRatio;
      s.ox=s.w/2-oldCenter[0]*s.scale;s.oy=s.h/2+oldCenter[1]*s.scale;
      contain(s);
    }
    schedule(s);
  }
  function line(c,x1,y1,x2,y2) {
    c.beginPath();c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();
  }
  function trace(s,ring,closed=true) {
    if (!ring.length) return;
    const c=s.ctx;c.beginPath();
    ring.forEach(([x,y],i)=>{
      const [px,py]=screen(s,x,y);
      if(i===0)c.moveTo(px,py);else c.lineTo(px,py);
    });
    if(closed)c.closePath();
  }
  function contains(ring,x,y) {
    let inside=false;
    for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
      const [ax,ay]=ring[i],[bx,by]=ring[j];
      if((ay>y)!==(by>y) && x<(bx-ax)*(y-ay)/(by-ay)+ax) inside=!inside;
    }
    return inside;
  }
  function segmentDistance(x,y,a,b) {
    const dx=b[0]-a[0],dy=b[1]-a[1];
    const t=clamp(((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy||1),0,1);
    return Math.hypot(x-a[0]-dx*t,y-a[1]-dy*t);
  }
  function roomBounds(ring) {
    const xs=ring.map(p=>p[0]),ys=ring.map(p=>p[1]);
    return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
  }
  function area(ring) {
    return Math.abs(ring.reduce((sum,p,i)=>{
      const q=ring[(i+1)%ring.length];return sum+p[0]*q[1]-p[1]*q[0];
    },0))/2;
  }
  function roomLabel(ring) {
    const [l,b,r,t]=roomBounds(ring);
    const y=(b+t)/2;
    // Use the widest interior horizontal span so concave rooms remain labelled inside.
    const crossings=[];
    for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
      const [ax,ay]=ring[i],[bx,by]=ring[j];
      if((ay>y)!==(by>y))crossings.push(ax+(bx-ax)*(y-ay)/(by-ay));
    }
    crossings.sort((a,b)=>a-b);
    let span=[l,r],best=0;
    for(let i=0;i+1<crossings.length;i+=2) {
      if(crossings[i+1]-crossings[i]>best) {
        span=[crossings[i],crossings[i+1]];best=span[1]-span[0];
      }
    }
    return {x:(span[0]+span[1])/2,y,width:best,height:t-b};
  }
  function openingVisible(s,o) {
    return s.layers.openings && (o.category==="window"?s.layers.windows:
      o.category==="cased"?s.layers.passages:s.layers.doors);
  }
  function drawOpening(s,o) {
    if(!openingVisible(s,o))return;
    const c=s.ctx, [a,b]=o.ring, [x1,y1]=screen(s,...a),[x2,y2]=screen(s,...b);
    const len=Math.hypot(x2-x1,y2-y1);
    if(len<.01)return;
    const nx=-(y2-y1)/len,ny=(x2-x1)/len;
    const selected=o.id===s.selectedOpening||o.id===s.hoverOpening;
    c.save();
    c.lineCap="butt";
    // Knock out the drawn wall, so an opening reads as an actual gap.
    c.strokeStyle="#191b20";c.lineWidth=selected?13:9;
    line(c,x1,y1,x2,y2);
    c.strokeStyle=o.color;c.lineWidth=selected?3.5:2;
    if(o.category==="window") {
      line(c,x1+nx*2.3,y1+ny*2.3,x2+nx*2.3,y2+ny*2.3);
      line(c,x1-nx*2.3,y1-ny*2.3,x2-nx*2.3,y2-ny*2.3);
    } else {
      if(o.category==="cased")c.setLineDash([4,3]);
      line(c,x1,y1,x2,y2);
      c.setLineDash([]);
    }
    const cap=selected?6:4.5;
    line(c,x1-nx*cap,y1-ny*cap,x1+nx*cap,y1+ny*cap);
    line(c,x2-nx*cap,y2-ny*cap,x2+nx*cap,y2+ny*cap);
    c.restore();
  }
  function drawPlan(s) {
    const c=s.ctx,d=s.data, {width,length}=d.floor;
    trace(s,d.boundary);c.fillStyle="#20252d";c.fill();
    const gx=d.grid?.x_positions||[],gy=d.grid?.y_positions||[];
    if(s.layers.grid && gx.length>1 && gy.length>1 && (gx[1]-gx[0])*s.scale>=5) {
      c.save();trace(s,d.boundary);c.clip();
      c.strokeStyle="#414a57";c.lineWidth=.65;
      const [gl,gb]=screen(s,gx[0],gy[0]),[gr,gt]=screen(s,gx.at(-1),gy.at(-1));
      for(const x of gx){const [px]=screen(s,x,0);line(c,px,gt,px,gb);}
      for(const y of gy){const [,py]=screen(s,0,y);line(c,gl,py,gr,py);}
      c.restore();
    }
    for(const room of d.rooms) {
      trace(s,room.ring);
      c.fillStyle=room.color+(room.id===s.hover?"85":d.opening_mode?"30":"45");c.fill();
      c.strokeStyle=d.opening_mode?"#83909d":room.color;
      c.lineWidth=room.id===s.hover?2.5:1.5;c.stroke();
    }
    if(d.heatmap?.cells?.length) {
      // Clip coverage cells to occupied room polygons, not the bounding plot.
      const occupied=new Path2D();
      for(const room of d.rooms) {
        room.ring.forEach((p,i)=>{const [x,y]=screen(s,p[0],p[1]);if(i)occupied.lineTo(x,y);else occupied.moveTo(x,y);});
        occupied.closePath();
      }
      c.save();c.clip(occupied);
      const size=d.heatmap.cell_size*s.scale;
      const max=Math.max(1,...d.heatmap.cells.map(cell=>cell[2]));
      for(const [x,y,value] of d.heatmap.cells) {
        const [left,top]=screen(s,x,y+d.heatmap.cell_size);
        const intensity=Math.min(1,value/max);
        c.fillStyle=`hsla(${45*(1-intensity)},90%,56%,${.28+.55*intensity})`;
        c.fillRect(left,top,size+.3,size+.3);
      }
      c.restore();
    }
    trace(s,d.boundary);c.strokeStyle="#aeb9c4";c.lineWidth=1.4;c.stroke();
    for(const room of d.rooms) {
      const label=roomLabel(room.ring),[x,y]=screen(s,label.x,label.y);
      const available=label.width*s.scale-8;
      if(available<28||label.height*s.scale<18)continue;
      c.save();trace(s,room.ring);c.clip();
      c.textAlign="center";c.fillStyle="#f2f4f7";
      c.font="12px system-ui, sans-serif";
      const words=room.label.split(" ");
      const rows=[];let row="";
      for(const word of words) {
        const next=row?row+" "+word:word;
        if(row&&c.measureText(next).width>available){rows.push(row);row=word;}
        else row=next;
      }
      if(row)rows.push(row);
      const nameHeight=rows.length*14;
      const secondary=room.flexibility_label;
      // On small rooms keep the name readable; the side panel and hover retain the score.
      const showSecondary=secondary&&nameHeight+17<=label.height*s.scale-6&&available>=45;
      const nameY=y-(showSecondary?8:0);
      if(nameHeight<=(label.height*s.scale-6)-(showSecondary?17:0)) {
        rows.forEach((text,i)=>c.fillText(text,x,nameY+(i-(rows.length-1)/2)*14,available));
      } else c.fillText(room.label,x,y,available);
      if(showSecondary) {
        c.font="11px system-ui, sans-serif";c.fillStyle="#e4e8ed";
        c.fillText(secondary,x,nameY+(rows.length-1)*7+15,available);
      }
      c.restore();
    }
    for(const opening of d.openings) {
      if(!openingVisible(s,opening))continue;
      if(d.opening_mode)drawOpening(s,opening);
      else {trace(s,opening.ring,false);c.strokeStyle=opening.color;c.lineWidth=4;c.stroke();}
    }
    if(s.layers.recesses) {
      for(const overlay of d.overlays) {
        const closed=overlay.closed??!overlay.dashed;
        trace(s,overlay.ring,closed);
        if(overlay.world_width) {
          c.save();c.strokeStyle=overlay.color+"32";c.lineWidth=overlay.world_width*s.scale;
          c.lineJoin="round";c.lineCap="round";c.stroke();c.restore();
        }
        c.strokeStyle=overlay.color;c.lineWidth=overlay.line_width??2;
        c.setLineDash(overlay.dashed?[6,4]:[]);
        if(closed&&!overlay.dashed){c.fillStyle=overlay.color+(overlay.fill_alpha??"30");c.fill();}
        c.stroke();c.setLineDash([]);
        if(overlay.endpoints&&overlay.ring.length>1) {
          const [a,b]=[overlay.ring[0],overlay.ring.at(-1)].map(p=>screen(s,p[0],p[1]));
          c.fillStyle=overlay.color;c.beginPath();c.arc(a[0],a[1],3.5,0,Math.PI*2);c.fill();
          c.beginPath();c.moveTo(b[0],b[1]-5);c.lineTo(b[0]+5,b[1]);c.lineTo(b[0],b[1]+5);
          c.lineTo(b[0]-5,b[1]);c.closePath();c.fill();
        }
      }
    }
    const [left,bottom]=screen(s,0,0),[right,top]=screen(s,width,length);
    c.font="12px system-ui, sans-serif";c.textAlign="center";c.fillStyle="#aeb9c4";
    c.fillText("BACK",(left+right)/2,top-15);
    c.fillText("FRONT",(left+right)/2,bottom+15);
    const room=d.rooms.find(r=>r.id===s.hover);
    const overlay=s.layers.recesses?d.overlays[s.overlay]:null;
    const u=d.units;
    const number=v=>Number(v.toFixed(2));
    const dimensions=u?number(width/u)+" × "+number(length/u)+" m":width+" × "+length+" u";
    let detail="";
    if(room) {
      const [l,b,r,t]=roomBounds(room.ring);
      detail=room.label+" · "+(u?number((r-l)/u)+" × "+number((t-b)/u)+" m bounds · "+
        number(area(room.ring)/(u*u))+" m²":number(area(room.ring))+" u²");
      if(room.flexibility_label)detail+=" · Flexibility: "+room.flexibility_label;
      if(room.flexibility_detail)detail+=" · "+room.flexibility_detail;
      if(room.evaluation_detail)detail+=" · "+room.evaluation_detail;
    }
    if(overlay)detail=overlay.label+" · "+overlay.detail;
    if(d.opening_mode) {
      const opening=d.openings.find(o=>o.id===(s.hoverOpening||s.selectedOpening)&&openingVisible(s,o));
      if(opening) {
        const [a,b]=opening.ring, width=Math.hypot(a[0]-b[0],a[1]-b[1]);
        detail=opening.label+" · "+(u?number(width/u)+" m":number(width)+" u")+
          (opening.rooms?" · "+opening.rooms:"");
      }
    }
    s.hud.textContent=[dimensions,d.rooms.length+" rooms",
      Math.round(100*s.scale/s.fit)+"% zoom",detail].filter(Boolean).join(" · ");
  }
  function draw(s) {
    const c=s.ctx,d=s.data;
    c.clearRect(0,0,s.w,s.h);
    c.fillStyle="#191b20";c.fillRect(0,0,s.w,s.h);
    c.font="12px system-ui, sans-serif";c.textBaseline="middle";
    if (!d.floor) {
      c.fillStyle="#aeb9c4";c.textAlign="center";
      c.fillText(d.message||"Select or import a hint map",s.w/2,s.h/2);
      s.hud.textContent="";return;
    }
    if (d.result) {drawPlan(s);return;}
    const {width,length}=d.floor, gx=d.grid.x_positions, gy=d.grid.y_positions;
    const [left,bottom]=screen(s,0,0), [right,top]=screen(s,width,length);
    c.fillStyle="#20252d";c.fillRect(left,top,right-left,bottom-top);
    c.save();
    c.beginPath();c.rect(left,top,right-left,bottom-top);c.clip();
    const [gl,gb]=screen(s,gx[0],gy[0]);
    const [gr,gt]=screen(s,gx.at(-1),gy.at(-1));
    c.fillStyle="#75beff09";c.fillRect(gl,gt,gr-gl,gb-gt);
    if ((gx[1]-gx[0])*s.scale>=5) {
      c.strokeStyle="#414a57";c.lineWidth=.65;
      for (const x of gx) {
        const [px]=screen(s,x,0);line(c,px,gt,px,gb);
      }
      for (const y of gy) {
        const [,py]=screen(s,0,y);line(c,gl,py,gr,py);
      }
    }
    c.setLineDash([5,4]);c.strokeStyle="#8190a3";c.lineWidth=1;
    c.strokeRect(gl,gt,gr-gl,gb-gt);c.restore();
    c.strokeStyle="#aeb9c4";c.lineWidth=1.4;c.strokeRect(left,top,right-left,bottom-top);
    c.fillStyle="#aeb9c4";c.textAlign="center";
    c.fillText("BACK",(left+right)/2,top-15);
    c.fillText("FRONT",(left+right)/2,bottom+15);
    const points=d.points.map(p => {
      const t=s.drag?.room===p.room && s.drag.target?.valid ? s.drag.target : p;
      return {p,xy:screen(s,t.x,t.y)};
    });
    const boxes=[];
    const intersects=(a,b)=>a.x<b.x+b.w && a.x+a.w>b.x && a.y<b.y+b.h && a.y+a.h>b.y;
    const ordered=[...points].sort((a,b)=>(a.p.room===s.room)-(b.p.room===s.room));
    for (const {p,xy:[x,y]} of ordered) {
      const active=p.room===s.room, hover=p.room===s.hover;
      if (active || hover) {
        c.beginPath();c.arc(x,y,11,0,2*Math.PI);c.strokeStyle=active?"#75beff":"#d4d4d4";
        c.lineWidth=2;c.stroke();
      }
      c.beginPath();c.arc(x,y,6,0,2*Math.PI);c.fillStyle=p.color;c.fill();
      c.lineWidth=1.3;c.strokeStyle="#191b20";c.stroke();
    }
    // Try the four sides of a point before allowing a label collision.
    // Selected room is labelled first so it remains legible in a crowded map.
    for (const {p,xy:[x,y]} of [...ordered].reverse()) {
      const w=c.measureText(p.label).width+10,h=19;
      const candidates=[
        {x:x+12,y:y-h/2,w,h},{x:x-w-12,y:y-h/2,w,h},
        {x:x-w/2,y:y+12,w,h},{x:x-w/2,y:y-h-12,w,h}
      ];
      const visible=b=>b.x>=2&&b.y>=2&&b.x+b.w<=s.w-2&&b.y+b.h<=s.h-2;
      const free=b=>!boxes.some(a=>intersects(a,b)) &&
        !points.some(q=>intersects({x:q.xy[0]-8,y:q.xy[1]-8,w:16,h:16},b));
      const box=candidates.find(b=>visible(b)&&free(b));
      if (!box) continue;
      boxes.push(box);
      c.fillStyle="#191b20e8";c.fillRect(box.x,box.y,w,h);
      c.fillStyle=p.room===s.room?"#ffffff":p.color;c.textAlign="left";
      c.fillText(p.label,box.x+5,box.y+h/2);
    }
    if (s.drag?.target && !s.drag.target.valid) {
      const [x,y]=screen(s,s.drag.target.x,s.drag.target.y);
      c.strokeStyle="#ff9397";c.lineWidth=2;
      line(c,x-6,y-6,x+6,y+6);line(c,x-6,y+6,x+6,y-6);
    }
    const p=selected(s);
    const grid=(gx[1]-gx[0]);
    const preview=s.drag?.target?.valid?s.drag.target:p;
    s.hud.textContent=s.message || [
      d.points.length+" hints", grid+" u grid", Math.round(100*s.scale/s.fit)+"% zoom",
      p? p.label+" ("+preview.x+", "+preview.y+")":""
    ].filter(Boolean).join(" · ");
  }
  function emit(s) {
    emitEvent(s.eventName,{
      token:s.data.token, room:s.room,
      positions:Object.fromEntries(s.data.points.map(p=>[p.room,[p.x,p.y]]))
    });
  }
  function hit(s,x,y) {
    let best=13,room=null;
    for (const p of s.data.points) {
      const [px,py]=screen(s,p.x,p.y), distance=Math.hypot(x-px,y-py);
      if (distance<best) {best=distance;room=p.room;}
    }
    return room;
  }
  function available(s,room,x,y) {
    return !s.data.points.some(p=>p.room!==room && p.x===x && p.y===y);
  }
  function target(s,room,x,y) {
    const gx=s.data.grid.x_positions.slice(1,-1),gy=s.data.grid.y_positions.slice(1,-1);
    const nx=nearest(gx,x),ny=nearest(gy,y);
    const {width,length}=s.data.floor;
    return {x:nx,y:ny,valid:x>=0&&x<=width&&y>=0&&y<=length&&
      nx>=0&&nx<=width&&ny>=0&&ny<=length&&available(s,room,nx,ny)};
  }
  function nudge(s,dx,dy) {
    if (s.data.result) return;
    const p=selected(s);
    if (s.locked || s.drag || !p) return;
    const gx=s.data.grid.x_positions,gy=s.data.grid.y_positions;
    const xi=gx.indexOf(p.x)+dx,yi=gy.indexOf(p.y)+dy;
    if (xi<=0||xi>=gx.length-1||yi<=0||yi>=gy.length-1) {
      s.message="Use interior grid nodes.";schedule(s);return;
    }
    const {width,length}=s.data.floor;
    if (gx[xi]<0||gx[xi]>width||gy[yi]<0||gy[yi]>length) {
      s.message="Keep hints within the floor.";schedule(s);return;
    }
    if (!available(s,p.room,gx[xi],gy[yi])) {
      s.message="That grid node is occupied.";schedule(s);return;
    }
    p.x=gx[xi];p.y=gy[yi];s.message="";emit(s);schedule(s);
  }
  function mount(canvas,hud,eventName) {
    const s={canvas,hud,eventName,ctx:canvas.getContext("2d"),data:{points:[]},
      w:0,h:0,scale:1,fit:1,ox:0,oy:0,frame:0,room:null,hover:null,drag:null,
      message:"",locked:false,overlay:null,hoverOpening:null,selectedOpening:null,
      layers:{grid:true,recesses:true,openings:true,doors:true,passages:true,windows:true}};
    canvas._ma1=s;
    const observer=new ResizeObserver(()=>resize(s));observer.observe(canvas);
    canvas.addEventListener("wheel",e=>{
      e.preventDefault();const [x,y]=local(s,e);
      zoom(s,x,y,Math.exp(-clamp(e.deltaY*(e.deltaMode===1?16:1),-250,250)*.0025));
    },{passive:false});
    canvas.addEventListener("pointerdown",e=>{
      if (s.locked||!s.data.floor||e.button!==0||s.drag) return;
      canvas.focus({preventScroll:true});
      const [x,y]=local(s,e), room=s.data.result?null:hit(s,x,y);
      s.message="";
      if (room!==null) {
        s.room=room;
        const p=selected(s),[px,py]=screen(s,p.x,p.y);
        s.drag={room,x,y,offsetX:x-px,offsetY:y-py,moved:false,target:null};
        emit(s);
      } else s.drag={room:null,x,y,ox:s.ox,oy:s.oy,moved:false};
      canvas.setPointerCapture(e.pointerId);
      canvas.style.cursor="grabbing";schedule(s);
    });
    canvas.addEventListener("pointermove",e=>{
      if (s.locked||!s.data.floor) return;
      const [x,y]=local(s,e);
      if (s.drag) {
        const d=s.drag;
        if (Math.hypot(x-d.x,y-d.y)>3) d.moved=true;
        if (!d.moved) return;
        if (d.room===null) {s.ox=d.ox+x-d.x;s.oy=d.oy+y-d.y;contain(s);}
        else {
          const [wx,wy]=world(s,x-d.offsetX,y-d.offsetY);
          d.target=target(s,d.room,wx,wy);
          s.message=d.target.valid?"":"Choose an unoccupied interior grid node.";
        }
      } else {
        if(s.data.result) {
          const [wx,wy]=world(s,x,y);
          s.hover=[...s.data.rooms].reverse().find(r=>contains(r.ring,wx,wy))?.id??null;
          s.overlay=null;
          s.hoverOpening=s.data.opening_mode?
            s.data.openings.find(o=>openingVisible(s,o)&&segmentDistance(wx,wy,o.ring[0],o.ring[1])*s.scale<8)?.id??null:null;
          if(s.layers.recesses) {
            for(let i=s.data.overlays.length-1;i>=0;i--) {
              const o=s.data.overlays[i];
              const near=o.ring.some((p,j)=>j>0&&segmentDistance(wx,wy,o.ring[j-1],p)*s.scale<7);
              if(near||((o.closed??!o.dashed)&&contains(o.ring,wx,wy))){s.overlay=i;break;}
            }
          }
          canvas.style.cursor="grab";
        } else {
          s.hover=hit(s,x,y);s.message="";
          canvas.style.cursor=s.hover!==null?"move":"grab";
        }
      }
      schedule(s);
    });
    canvas.addEventListener("pointerup",e=>{
      const d=s.drag;s.drag=null;
      if (canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId);
      if (d && d.room!==null && d.moved && d.target?.valid && !s.locked) {
        const p=s.data.points.find(p=>p.room===d.room);
        p.x=d.target.x;p.y=d.target.y;emit(s);
      }
      canvas.style.cursor="grab";schedule(s);
    });
    canvas.addEventListener("pointercancel",()=>{s.drag=null;s.message="";schedule(s);});
    canvas.addEventListener("pointerleave",()=>{s.hover=null;s.overlay=null;s.hoverOpening=null;schedule(s);});
    canvas.addEventListener("keydown",e=>{
      if (e.key==="Home") {e.preventDefault();fit(s);return;}
      if (e.key==="+"||e.key==="="||e.key==="-") {
        e.preventDefault();zoom(s,s.w/2,s.h/2,e.key==="-"?1/1.35:1.35);return;
      }
      const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,1],ArrowDown:[0,-1]};
      if (moves[e.key]) {
        e.preventDefault();
        if(s.data.result&&s.data.floor) {
          const [dx,dy]=moves[e.key];s.ox-=dx*50;s.oy+=dy*50;contain(s);schedule(s);
        } else nudge(s,...moves[e.key]);
      }
    });
    return s;
  }
  window.ma1HintEditor={
    receive(canvas,hud,eventName,data) {
      if (!canvas||!hud) return;
      const s=canvas._ma1||mount(canvas,hud,eventName);
      const old=s.data;
      const preserve=data.result&&old.result&&data.floor&&old.floor&&data.case===old.case&&
        JSON.stringify(data.bounds)===JSON.stringify(old.bounds);
      s.data=data;s.room=null;s.hover=null;s.overlay=null;s.hoverOpening=null;s.message="";
      if(!data.openings?.some(o=>o.id===s.selectedOpening))s.selectedOpening=null;
      if(!preserve)s.drag=null;
      if (!s.w) resize(s);else if(preserve)schedule(s);else fit(s);
    },
    selectOpening(canvas,id) {
      const s=canvas?._ma1;
      if(s){s.selectedOpening=id;schedule(s);}
    },
    setLayer(canvas,name,visible) {
      const s=canvas?._ma1;
      if(s&&Object.hasOwn(s.layers,name)){
        s.layers[name]=!!visible;s.overlay=null;
        if(name==="openings"&&!visible){s.hoverOpening=null;s.selectedOpening=null;}
        schedule(s);
      }
    },
    camera(canvas,action) {
      const s=canvas?._ma1;if (!s) return;
      if (action==="fit") fit(s);else zoom(s,s.w/2,s.h/2,action==="in"?1.35:1/1.35);
    },
    selectRoom(canvas,room) {
      const s=canvas?._ma1;if (!s) return;
      s.room=s.data.points.some(p=>p.room===room)?room:null;s.message="";schedule(s);
    },
    nudge(canvas,dx,dy) {const s=canvas?._ma1;if(s)nudge(s,dx,dy);},
    lock(canvas,locked) {const s=canvas?._ma1;if(s){s.locked=locked;if(locked)s.drag=null;schedule(s);}}
  };
})();
"""
