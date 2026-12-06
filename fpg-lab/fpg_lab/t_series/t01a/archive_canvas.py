"""Browser-native archive canvases; no changes to candidate search or storage."""

from __future__ import annotations

import json
import math

from nicegui import ui

from fpg_lab.visualization.figures import ROOM_COLORS


def flat_index(cell, dimensions):
    """Mixed-radix address, with the last descriptor varying fastest."""
    if len(cell) != len(dimensions):
        raise ValueError("Archive address has the wrong dimension count")
    index = 0
    for value, size in zip(cell, dimensions, strict=True):
        if size < 1 or not 0 <= value < size:
            raise ValueError("Archive address is outside its dimension")
        index = index * size + value
    return index


def canvas_payload(data, selected=None, *, isolate=False):
    dimensions = list(data.get("dimensions") or [])
    capacity = math.prod(dimensions) if dimensions else 0
    columns = min(capacity, math.ceil(math.sqrt(capacity * 1.6))) if capacity else 0
    rows = math.ceil(capacity / columns) if columns else 0
    applicable = data.get("relative_applicable", True)
    axes = list(data.get("axes") or [])
    for i, size in enumerate(dimensions if not axes else []):
        if i < 2:
            name = ("Relative X", "Relative Y")[i]
            axes.append({
                "name": name,
                "description": ("Private relative to public: left to right",
                                "Private relative to public: front to rear")[i],
                "min": -1 if applicable else 0,
                "max": 1 if applicable else 0,
                "kind": "position" if applicable else "na",
                "bins": size,
            })
        elif i == 2:
            axes.append({"name": "Retained hallways", "description": "Number after circulation",
                         "min": 0, "max": size - 1, "kind": "count", "bins": size})
        else:
            # Additional descriptors require their real ranges before plotting raw values.
            axes.append({"name": f"Dimension {i + 1}", "description": "Archive bin",
                         "min": 0, "max": size - 1, "kind": "bin", "bins": size})
    elites = []
    for elite in data.get("elites", []):
        if not dimensions:
            continue
        cell = elite["cell"]
        measures = elite.get("measures") or []
        values = [
            cell[i] if axis["kind"] == "bin" or i >= len(measures) else measures[i]
            for i, axis in enumerate(axes)
        ]
        # Undefined hallway spread is encoded as zero only for archive indexing.
        for i, axis in enumerate(axes):
            if axis.get("key") == "hallway_spread" and axis["kind"] != "na" and measures[2] < 2:
                values[i] = None
        elites.append({
            "index": flat_index(cell, dimensions), "cell": cell,
            "values": values, "score": elite["score"], "id": elite["evaluation_id"],
        })
    return {
        "dimensions": dimensions, "capacity": capacity, "columns": columns, "rows": rows,
        "axes": axes, "elites": elites, "selected": list(selected) if selected is not None else None,
        "isolate": isolate,
    }


class ArchiveCanvas:
    """A persistent canvas that keeps the camera on live data updates."""

    def __init__(self, mode, on_select=None):
        self.mode = mode
        with ui.element("div").classes("t01a-canvas-shell"):
            self.canvas = ui.element("canvas").classes("t01a-native-canvas").props(
                'tabindex=0 aria-label="Interactive visualization; wheel to zoom, drag to pan"'
            )
            self.tooltip = ui.element("div").classes("t01a-canvas-tooltip")
            self.hud = ui.label().classes("t01a-canvas-hud")
        self.event_name = f"t01a_archive_select_{self.canvas.id}"

        def select(event):
            args = event.args
            cell = args.get("cell") if isinstance(args, dict) else None
            if isinstance(cell, list) and all(type(v) is int for v in cell):
                on_select(tuple(cell))

        if on_select is not None:
            ui.on(self.event_name, select)

    def update(self, data, selected, *, isolate=False):
        self.send(canvas_payload(data, selected, isolate=isolate))

    def send(self, data):
        payload = json.dumps(data, allow_nan=False, separators=(",", ":"))
        ui.run_javascript(
            f"window.t01aArchive.receive(getHtmlElement({self.canvas.id}),"
            f"getHtmlElement({self.tooltip.id}),getHtmlElement({self.hud.id}),"
            f"{json.dumps(self.mode)},{json.dumps(self.event_name)},{payload})"
        )

    def camera(self, action):
        ui.run_javascript(
            f"window.t01aArchive.camera(getHtmlElement({self.canvas.id}),{json.dumps(action)})"
        )


def hint_payload(record, *, raw=False, refined=True, routes=False, grid=True,
                 labels=True, removed=False):
    """Project stored hint-map layers without rerunning refinement or scoring."""
    record = record or {}
    before, after = record.get("raw") or {}, record.get("refined") or {}
    candidate_grid = (after.get("grid") or before.get("grid") or {})
    xs, ys = candidate_grid.get("x_positions") or [], candidate_grid.get("y_positions") or []
    bounds = [min(xs), min(ys), max(xs), max(ys)] if xs and ys else []

    def key(p):
        return (p.get("room_id"), p.get("hint_index", 0))

    def point(p):
        return {
            "x": p["x"], "y": p["y"],
            "label": str(p.get("room_id", "Hint")).replace("_", " ").title(),
            "color": ROOM_COLORS.get(str(p.get("room_type", "")), "#b0b0b0"),
        }

    raw_points = before.get("points", [])
    refined_points = after.get("points", [])
    retained = {key(p) for p in refined_points}
    removed_keys = {key(p) for p in raw_points if key(p) not in retained} if after else set()
    removed_points = [point(p) for p in raw_points if key(p) in removed_keys]
    circulation = ((record.get("circulation") or {}).get("result") or {})
    final_routes = (circulation.get("final_circulation") or {}).get("routes") or []
    return {
        "dimensions": bounds, "bounds": bounds, "capacity": 0, "axes": [], "elites": [],
        "selected": None, "grid": {"x": xs, "y": ys}, "show_grid": grid,
        "raw": [point(p) for p in raw_points if not removed or key(p) not in removed_keys] if raw else [],
        "refined": [point(p) for p in refined_points] if refined else [],
        "removed": removed_points if removed else [],
        "routes": [
            {"nodes": route.get("nodes", []), "traffic": route.get("traffic_class", "")}
            for route in final_routes
        ] if routes else [],
        "labels": labels, "raw_available": bool(before), "refined_available": bool(after),
        "raw_visible": raw, "refined_visible": refined, "routes_visible": routes,
        "routes_available": bool(final_routes), "evaluation_id": record.get("evaluation_id"),
        "available": bool(bounds),
    }


def install_canvas_script():
    ui.add_head_html("<script>" + _SCRIPT + "</script>")


_SCRIPT = r"""
(() => {
  const empty = '#153f77', background = '#191b20', text = '#e1e5ec';
  const stops = [[44,104,218],[47,177,220],[65,191,132],[244,199,64],[224,61,61]];
  const color = score => {
    const q = Math.max(0,Math.min(100,score))/25;
    const i = Math.min(3,Math.floor(q)), t = q-i;
    return 'rgb('+stops[i].map((v,j)=>Math.round(v+(stops[i+1][j]-v)*t)).join(',')+')';
  };
  const same = (a,b) => a && b && a.length===b.length && a.every((v,i)=>v===b[i]);
  const clamp = (v,lo,hi) => Math.max(lo,Math.min(hi,v));
  const decode = (index,dims) => {
    const cell = Array(dims.length);
    for(let i=dims.length-1;i>=0;i--) { cell[i]=index%dims[i]; index=Math.floor(index/dims[i]); }
    return cell;
  };
  function cellDescription(s, cell, elite) {
    const lines = ['Cell ('+cell.join(', ')+')'];
    s.data.axes.forEach((a,i) => {
      let value = cell[i];
      if(a.kind==='position') {
        if(a.key==='hallway_spread' && cell[2]<2) {
          value=value===0?'Not applicable':'Unreachable (fewer than 2 hallways)';
        } else {
          const [min,max]=a.range||[a.min,a.max];
          const lo=value===0?a.min:min+(max-min)*value/a.bins;
          const hi=value===a.bins-1?a.max:min+(max-min)*(value+1)/a.bins;
          value=lo.toFixed(2)+' to '+hi.toFixed(2);
          if(elite&&elite.values[i]!==null) value+=' · actual '+Number(elite.values[i]).toFixed(3);
        }
      } else if(a.kind==='na') value='Not applicable';
      lines.push(a.name+': '+value);
    });
    lines.push(elite ? 'Evaluation #'+elite.id+' · Score '+elite.score.toFixed(2) : 'Empty archive cell');
    return lines.join('\n');
  }
  function world(s) {
    if(s.mode==='heatmap') return [s.data.columns||1,s.data.rows||1];
    if(s.mode==='hints') {
      const b=s.data.bounds||[];
      if(!b.length)return [1,1];
      const width=Math.max(1,b[2]-b[0]),height=Math.max(1,b[3]-b[1]),pad=Math.max(width,height)*.075;
      return [width+2*pad,height+2*pad];
    }
    return [Math.max(920,s.data.axes.length*170),520];
  }
  function resize(s) {
    const rect=s.canvas.getBoundingClientRect();
    if(!rect.width||!rect.height) return;
    const oldW=s.w, oldH=s.h, oldFit=s.fit;
    s.w=rect.width; s.h=rect.height;
    const dpr=Math.min(window.devicePixelRatio||1,2);
    s.canvas.width=Math.round(s.w*dpr); s.canvas.height=Math.round(s.h*dpr);
    s.ctx.setTransform(dpr,0,0,dpr,0,0);
    const [ww,wh]=world(s);
    s.fit=Math.max(.000001,Math.min((s.w-32)/ww,(s.h-32)/wh));
    if(!s.initialized || s.resetPending || !oldFit) {
      s.zoom=s.fit; s.x=(s.w-ww*s.zoom)/2; s.y=(s.h-wh*s.zoom)/2;
      s.initialized=true; s.resetPending=false;
    } else {
      const cx=(oldW/2-s.x)/s.zoom, cy=(oldH/2-s.y)/s.zoom;
      s.zoom=Math.max(s.fit,s.zoom/oldFit*s.fit);
      s.x=s.w/2-cx*s.zoom; s.y=s.h/2-cy*s.zoom;
    }
    contain(s); schedule(s);
  }
  function contain(s) {
    const [ww,wh]=world(s), w=ww*s.zoom, h=wh*s.zoom;
    s.x=w<s.w ? (s.w-w)/2 : clamp(s.x,s.w-w-12,12);
    s.y=h<s.h ? (s.h-h)/2 : clamp(s.y,s.h-h-12,12);
  }
  function zoomAt(s,px,py,factor) {
    if(!s.initialized) return;
    const old=s.zoom;
    const maximum=s.mode==='heatmap'?Math.max(s.fit*12,180):s.fit*12;
    s.zoom=clamp(old*factor,s.fit,maximum);
    s.x=px-(px-s.x)*s.zoom/old;
    s.y=py-(py-s.y)*s.zoom/old;
    contain(s); hideTip(s); schedule(s);
  }
  function fit(s) {
    s.resetPending=true;
    resize(s); hideTip(s);
  }
  function schedule(s) {
    if(s.frame) return;
    s.frame=requestAnimationFrame(()=>{s.frame=0; draw(s);});
  }
  function hideTip(s) {
    s.tooltip.style.display='none';
    if(s.hover!==null) {s.hover=null; schedule(s);}
  }
  function tip(s,p,description) {
    s.tooltip.textContent=description;
    s.tooltip.style.display='block';
    const tw=s.tooltip.offsetWidth, th=s.tooltip.offsetHeight;
    s.tooltip.style.left=clamp(p.x+14,6,Math.max(6,s.w-tw-6))+'px';
    s.tooltip.style.top=clamp(p.y+14,6,Math.max(6,s.h-th-6))+'px';
  }
  function draw(s) {
    if(!s.initialized || !s.w || !s.h) return;
    const ctx=s.ctx;
    ctx.fillStyle=background; ctx.fillRect(0,0,s.w,s.h);
    if(s.mode==='heatmap') drawHeatmap(s); else if(s.mode==='hints') drawHints(s); else drawParallel(s);
  }
  function drawHeatmap(s) {
    const {ctx:c,data:d,zoom:z,x,y,w,h}=s;
    if(!d.capacity) {
      c.fillStyle=empty; c.fillRect(0,0,w,h);
      c.fillStyle=text; c.font='15px sans-serif'; c.textAlign='center';
      c.fillText('Preparing archive dimensions…',w/2,h/2);
      s.hud.textContent='Waiting for preprocessing'; return;
    }
    // At low zoom, aggregate visible cells into screen-sized tiles by maximum score.
    // No dense array of empty cells is allocated.
    const block=Math.max(1,2**Math.ceil(Math.log2(5/z)));
    s.block=block;
    c.save(); c.beginPath(); c.rect(x,y,d.columns*z,d.rows*z); c.clip();
    c.fillStyle=empty; c.fillRect(x,y,d.columns*z,d.rows*z);
    // Unused slots in the final flattened row are not archive cells.
    const remaining=d.capacity%d.columns;
    if(remaining) {
      c.fillStyle=background;
      c.fillRect(x+remaining*z,y+(d.rows-1)*z,(d.columns-remaining)*z,z);
    }
    const tiles=new Map();
    const x0=Math.max(0,Math.floor(-x/z)), y0=Math.max(0,Math.floor(-y/z));
    const x1=Math.min(d.columns,Math.ceil((w-x)/z)), y1=Math.min(d.rows,Math.ceil((h-y)/z));
    for(const e of d.elites) {
      const col=e.index%d.columns, row=Math.floor(e.index/d.columns);
      if(col<x0-block||col>=x1+block||row<y0-block||row>=y1+block) continue;
      const bx=Math.floor(col/block)*block, by=Math.floor(row/block)*block, key=by*d.columns+bx;
      const previous=tiles.get(key);
      if(!previous||e.score>previous.score) tiles.set(key,{bx,by,score:e.score});
    }
    for(const t of tiles.values()) {
      c.fillStyle=color(t.score);
      c.fillRect(x+t.bx*z,y+t.by*z,Math.min(block,d.columns-t.bx)*z,Math.min(block,d.rows-t.by)*z);
    }
    // Restore padding after aggregate tiles cross the final partial row.
    if(remaining) {
      c.fillStyle=background;
      c.fillRect(x+remaining*z,y+(d.rows-1)*z,(d.columns-remaining)*z,z);
    }
    if(block===1&&z>=14) {
      c.beginPath(); c.strokeStyle='rgba(12,22,38,.46)'; c.lineWidth=1;
      for(let i=x0;i<=x1;i++) {c.moveTo(x+i*z,y+y0*z);c.lineTo(x+i*z,y+y1*z);}
      for(let j=y0;j<=y1;j++) {c.moveTo(x+x0*z,y+j*z);c.lineTo(x+x1*z,y+j*z);}
      c.stroke();
      if(z>=38) {
        c.textAlign='center'; c.textBaseline='middle'; c.font='600 '+Math.min(16,z*.28)+'px sans-serif';
        for(const e of d.elites) {
          const col=e.index%d.columns,row=Math.floor(e.index/d.columns);
          if(col<x0||col>=x1||row<y0||row>=y1) continue;
          c.fillStyle=e.score>=42&&e.score<82?'#142331':'#fff';
          c.fillText(e.score.toFixed(1),x+(col+.5)*z,y+(row+.5)*z);
        }
      }
      const selected=d.elites.find(e=>same(e.cell,d.selected));
      if(selected) {
        c.strokeStyle='#fff'; c.lineWidth=2;
        c.strokeRect(x+(selected.index%d.columns)*z+2,y+Math.floor(selected.index/d.columns)*z+2,z-4,z-4);
      }
      if(s.hover!==null) {
        c.strokeStyle='#dae5ff'; c.lineWidth=1.5;
        c.strokeRect(x+(s.hover%d.columns)*z+1,y+Math.floor(s.hover/d.columns)*z+1,z-2,z-2);
      }
    }
    c.restore();
    s.hud.textContent=d.columns+' × '+d.rows+' map · '+(block===1?'1 cell / tile':'up to '+block*block+' cells / tile · max score')
      +' · '+Math.round(100*z/s.fit)+'% zoom'+(block!==1||z<18?' · zoom in for cell details':'');
  }
  function drawHints(s) {
    const c=s.ctx,d=s.data;
    if(!d.available) {
      c.fillStyle='#aeb9c9';c.textAlign='center';c.textBaseline='middle';c.font='15px sans-serif';
      c.fillText(d.evaluation_id?'No hint geometry recorded for this evaluation':'Waiting for recorded hint maps',s.w/2,s.h/2);
      s.hud.textContent='No hint geometry';return;
    }
    const [minX,minY,maxX,maxY]=d.bounds;
    const width=Math.max(1,maxX-minX),height=Math.max(1,maxY-minY),pad=Math.max(width,height)*.075;
    const px=x=>s.x+(x-minX+pad)*s.zoom, py=y=>s.y+(maxY-y+pad)*s.zoom;
    const left=px(minX),right=px(maxX),top=py(maxY),bottom=py(minY);
    c.fillStyle='#222932';c.fillRect(left,top,right-left,bottom-top);
    if(d.show_grid) {
      c.strokeStyle='#36404c';c.lineWidth=.7;c.beginPath();
      let last=-Infinity;
      for(const x of d.grid.x){const v=px(x);if(v<0||v>s.w||v-last<3)continue;c.moveTo(v,top);c.lineTo(v,bottom);last=v;}
      last=Infinity;
      for(const y of d.grid.y){const v=py(y);if(v<0||v>s.h||last-v<3)continue;c.moveTo(left,v);c.lineTo(right,v);last=v;}
      c.stroke();
    }
    c.strokeStyle='#9ba8b8';c.lineWidth=1.6;c.strokeRect(left,top,right-left,bottom-top);
    c.fillStyle='#aeb9c9';c.textAlign='center';c.textBaseline='top';c.font='12px sans-serif';
    c.fillText('FRONT · Y = '+minY,(left+right)/2,bottom+7);
    for(const route of d.routes) {
      if(route.nodes.length<2)continue;
      c.beginPath();
      route.nodes.forEach((p,i)=>{if(i)c.lineTo(px(p.x),py(p.y));else c.moveTo(px(p.x),py(p.y));});
      c.strokeStyle=route.traffic==='public'?'#75beff':route.traffic==='private'?'#d99dc2':'#b7c8db';
      c.lineWidth=2.2;c.globalAlpha=.65;c.stroke();c.globalAlpha=1;
    }
    const refinedAt=new Set(d.refined.map(p=>p.x+','+p.y));
    function marker(p,kind) {
      const x=px(p.x),y=py(p.y),ghost=kind!=='refined';
      if(x<-25||x>s.w+25||y<-25||y>s.h+25)return;
      const overlap=kind==='raw'&&refinedAt.has(p.x+','+p.y);
      c.beginPath();c.arc(x,y,ghost?8:6,0,2*Math.PI);
      if(ghost) {
        c.strokeStyle=kind==='removed'?'#e9b96e':p.color;
        c.lineWidth=1.8;c.setLineDash(kind==='removed'?[3,3]:[]);c.stroke();c.setLineDash([]);
      } else {
        c.fillStyle=p.color;c.fill();c.strokeStyle='#191b20';c.lineWidth=1.2;c.stroke();
      }
      if(d.labels&&!overlap) {
        c.font='12px sans-serif';c.textAlign='center';c.textBaseline='bottom';
        c.strokeStyle='#191b20';c.lineWidth=3;c.strokeText(p.label,x,y-10);
        c.fillStyle=kind==='removed'?'#e9b96e':p.color;c.fillText(p.label,x,y-10);
      }
    }
    for(const p of d.raw)marker(p,'raw');
    for(const p of d.removed)marker(p,'removed');
    for(const p of d.refined)marker(p,'refined');
    const notes=[];
    if(d.raw_visible&&!d.raw_available)notes.push('Raw unavailable');
    if(d.refined_visible&&!d.refined_available)notes.push('Refined unavailable');
    if(d.routes_visible&&!d.routes_available)notes.push('No recorded final routes');
    if(!d.raw_visible&&!d.refined_visible)notes.push('Hint layers hidden');
    s.hud.textContent='Evaluation #'+d.evaluation_id+' · '+Math.round(100*s.zoom/s.fit)+'% zoom · project units'
      +(notes.length?' · '+notes.join(' · '):'');
  }
  function axisPoint(s,i,value) {
    const [ww,wh]=world(s), a=s.data.axes[i], top=62, bottom=wh-52;
    const ratio=a.max===a.min?.5:clamp((value-a.min)/(a.max-a.min),0,1);
    const xx=s.data.axes.length===1?ww/2:100+i*(ww-200)/(s.data.axes.length-1);
    return [s.x+xx*s.zoom,s.y+(bottom-(bottom-top)*ratio)*s.zoom];
  }
  function drawLine(s,e,alpha,width) {
    const c=s.ctx; c.beginPath();
    e.values.forEach((v,i)=>{if(v===null)return;const p=axisPoint(s,i,v);if(i)c.lineTo(...p);else c.moveTo(...p);});
    c.strokeStyle=color(e.score); c.lineWidth=width;c.globalAlpha=alpha;c.stroke();c.globalAlpha=1;
    if(e.values.length===1) {const p=axisPoint(s,0,e.values[0]);c.fillStyle=color(e.score);c.beginPath();c.arc(...p,3,0,Math.PI*2);c.fill();}
  }
  function drawParallel(s) {
    const c=s.ctx,d=s.data;
    if(!d.axes.length) {
      c.fillStyle=text;c.font='15px sans-serif';c.textAlign='center';
      c.fillText('Waiting for archive dimensions…',s.w/2,s.h/2);
      s.hud.textContent='Waiting for preprocessing';return;
    }
    const fs=clamp(13*s.zoom,10,19), alpha=d.elites.length>500?.15:d.elites.length>80?.32:.65;
    c.font=fs+'px sans-serif';c.textBaseline='middle';
    d.axes.forEach((a,i)=>{
      const [xx,top]=axisPoint(s,i,a.max), [,bottom]=axisPoint(s,i,a.min);
      const [ww,wh]=world(s), t=s.y+62*s.zoom, b=s.y+(wh-52)*s.zoom;
      c.strokeStyle='#627083';c.lineWidth=1;c.beginPath();c.moveTo(xx,t);c.lineTo(xx,b);c.stroke();
      c.fillStyle=text;c.textAlign='center';c.font='600 '+fs+'px sans-serif';
      c.fillText(a.name,xx,s.y+32*s.zoom);
      c.font=fs+'px sans-serif';c.textAlign='right';
      let ticks=a.kind==='na'?[0]:a.kind==='count'||a.kind==='bin'?
        Array.from({length:Math.min(6,a.max+1)},(_,j)=>Math.round(j*a.max/Math.max(1,Math.min(6,a.max+1)-1))):
        Array.from({length:5},(_,j)=>Number((a.min+(a.max-a.min)*j/4).toFixed(3)));
      for(const tick of ticks) {
        const [,yy]=axisPoint(s,i,tick);
        c.strokeStyle='#78879b';c.beginPath();c.moveTo(xx-4,yy);c.lineTo(xx+4,yy);c.stroke();
        c.fillStyle='#aeb9c9';c.fillText(a.kind==='na'?'N/A':String(tick),xx-8,yy);
      }
    });
    const selected=d.elites.find(e=>same(e.cell,d.selected)), hovered=s.byIndex.get(s.hover);
    if(!d.isolate||!selected)for(const e of s.sorted) drawLine(s,e,alpha,1.5);
    if(selected) {
      // A bright halo separates the chosen line from overlapping elites.
      c.beginPath();selected.values.forEach((v,i)=>{if(v===null)return;const p=axisPoint(s,i,v);if(i)c.lineTo(...p);else c.moveTo(...p);});
      c.strokeStyle='#f0f3f8';c.lineWidth=6;c.globalAlpha=.8;c.stroke();c.globalAlpha=1;
      drawLine(s,selected,1,3.5);
    }
    if(hovered&&hovered!==selected&&!d.isolate) drawLine(s,hovered,1,3);
    if(!d.elites.length) {
      c.fillStyle='#aeb9c9';c.textAlign='center';c.font='15px sans-serif';
      c.fillText('No occupied archive cells yet',s.w/2,s.h/2);
    }
    s.hud.textContent=d.elites.length+' retained elites · '+d.axes.length+' dimensions · '+Math.round(100*s.zoom/s.fit)+'% zoom';
  }
  function hit(s,p) {
    if(!s.data.capacity) return null;
    if(s.mode==='heatmap') {
      if(s.block!==1||s.zoom<18) return null;
      const col=Math.floor((p.x-s.x)/s.zoom), row=Math.floor((p.y-s.y)/s.zoom), idx=row*s.data.columns+col;
      return col>=0&&col<s.data.columns&&row>=0&&row<s.data.rows&&idx<s.data.capacity?idx:null;
    }
    let nearest=null, best=8**2;
    for(const e of s.sorted) {
      if(s.data.isolate&&!same(e.cell,s.data.selected))continue;
      const pts=e.values.flatMap((v,i)=>v===null?[]:[axisPoint(s,i,v)]);
      if(pts.length===1) pts.push(pts[0]);
      for(let i=1;i<pts.length;i++) {
        const [ax,ay]=pts[i-1], [bx,by]=pts[i], dx=bx-ax,dy=by-ay;
        const t=clamp(((p.x-ax)*dx+(p.y-ay)*dy)/(dx*dx+dy*dy||1),0,1);
        const dist=(p.x-ax-t*dx)**2+(p.y-ay-t*dy)**2;
        if(dist<=best){best=dist;nearest=e.index;}
      }
    }
    return nearest;
  }
  function local(s,event) {
    const r=s.canvas.getBoundingClientRect();return {x:event.clientX-r.left,y:event.clientY-r.top};
  }
  function hover(s,p) {
    const index=hit(s,p);
    if(index===null) {hideTip(s);return;}
    const e=s.byIndex.get(index);
    s.hover=index;tip(s,p,cellDescription(s,decode(index,s.data.dimensions),e));schedule(s);
  }
  function mount(canvas,tooltip,hud,mode,eventName) {
    const s={canvas,tooltip,hud,mode,eventName,ctx:canvas.getContext('2d'),data:{axes:[],elites:[],dimensions:[]},
      byIndex:new Map(),sorted:[],hover:null,frame:0,drag:null,initialized:false,resetPending:true,w:0,h:0,fit:1,zoom:1,x:0,y:0};
    canvas._t01a=s;
    const observer=new ResizeObserver(()=>resize(s));observer.observe(canvas);
    canvas.addEventListener('wheel',event=>{
      event.preventDefault();const p=local(s,event);
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?s.h:1);
      zoomAt(s,p.x,p.y,Math.exp(-clamp(delta,-250,250)*.0025));
    },{passive:false});
    canvas.addEventListener('pointerdown',event=>{
      if(event.button!==0)return;
      canvas.focus({preventScroll:true});
      const p=local(s,event);s.drag={x:p.x,y:p.y,ox:s.x,oy:s.y,moved:false};
      canvas.setPointerCapture(event.pointerId);hideTip(s);
    });
    canvas.addEventListener('pointermove',event=>{
      const p=local(s,event);
      if(s.drag) {
        if(Math.hypot(p.x-s.drag.x,p.y-s.drag.y)>3)s.drag.moved=true;
        if(s.drag.moved){s.x=s.drag.ox+p.x-s.drag.x;s.y=s.drag.oy+p.y-s.drag.y;contain(s);schedule(s);}
      } else {
        s.pointer=p;
        if(!s.hoverFrame) s.hoverFrame=requestAnimationFrame(()=>{s.hoverFrame=0;if(!s.drag&&s.pointer)hover(s,s.pointer);});
      }
    });
    canvas.addEventListener('pointerup',event=>{
      const drag=s.drag;s.drag=null;
      if(canvas.hasPointerCapture(event.pointerId))canvas.releasePointerCapture(event.pointerId);
      if(!drag||drag.moved)return;
      const p=local(s,event), index=hit(s,p), e=s.byIndex.get(index);
      if(e)emitEvent(s.eventName,{cell:e.cell});
      hover(s,p);
    });
    canvas.addEventListener('pointercancel',()=>{s.drag=null;hideTip(s);});
    canvas.addEventListener('pointerleave',()=>{s.pointer=null;hideTip(s);});
    canvas.addEventListener('dblclick',event=>{event.preventDefault();const p=local(s,event);zoomAt(s,p.x,p.y,1.6);});
    canvas.addEventListener('keydown',event=>{
      if(!['+','=','-','Home','ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
      event.preventDefault();
      if(event.key==='Home')fit(s);
      else if(['+','=','-'].includes(event.key))zoomAt(s,s.w/2,s.h/2,event.key==='-'?1/1.35:1.35);
      else {s.x+=event.key==='ArrowLeft'?50:event.key==='ArrowRight'?-50:0;
        s.y+=event.key==='ArrowUp'?50:event.key==='ArrowDown'?-50:0;contain(s);hideTip(s);schedule(s);}
    });
    return s;
  }
  window.t01aArchive={
    receive(canvas,tooltip,hud,mode,eventName,data) {
      if(!canvas||!tooltip||!hud)return;
      const s=canvas._t01a||mount(canvas,tooltip,hud,mode,eventName);
      // An evaluation without geometry does not reset a previously positioned hint camera.
      if(mode==='hints'&&!data.available&&s.data.bounds?.length) {
        data.bounds=s.data.bounds;data.dimensions=s.data.dimensions;
      }
      const changed=!same(s.data.dimensions,data.dimensions);
      s.data=data;s.byIndex=new Map(data.elites.map(e=>[e.index,e]));
      s.sorted=[...data.elites].sort((a,b)=>a.score-b.score);
      if(changed||!s.initialized){s.resetPending=true;resize(s);}else schedule(s);
      if(s.pointer&&!s.drag&&s.initialized)hover(s,s.pointer);
    },
    camera(canvas,action) {
      const s=canvas&&canvas._t01a;if(!s)return;
      if(action==='fit')fit(s);else zoomAt(s,s.w/2,s.h/2,action==='in'?1.35:1/1.35);
    }
  };
})();
"""
