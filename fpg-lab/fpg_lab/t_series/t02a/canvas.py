"""Trial-local native canvas, adapted from T01A's camera and interaction patterns."""
import json
import math

from nicegui import ui
from fpg_lab.visualization.figures import ROOM_COLORS


def unflatten(index, dimensions):
    cell = []
    for size in reversed(dimensions):
        index, value = divmod(index, size)
        cell.append(value)
    return list(reversed(cell))


def archive_payload(data, selected=None, *, isolate=False):
    dims = data.get("dimensions") or []
    capacity = math.prod(dims) if dims else 0
    cols = min(capacity, math.ceil(math.sqrt(capacity * 1.6))) if capacity else 0
    axes = []
    for axis in data.get("axes", []):
        lo, hi = axis["range"]
        kind = "position" if axis["applicable"] else "na"
        if axis["key"] == "hallway_count":
            kind, lo, hi = "count", math.ceil(lo), math.floor(hi)
        if kind == "na":
            lo = hi = 0
        axes.append({**axis, "name": axis["label"], "kind": kind, "min":lo, "max":hi})
    elites = []
    for e in data.get("elites", []):
        cell = unflatten(e["cell"], dims)
        values = [v if a["kind"] != "na" else 0. for a, v in zip(axes, e["measures"], strict=True)]
        for a,v in zip(axes,values,strict=True):
            if a["kind"] == "position":
                a["min"] = min(a["min"],v)
                a["max"] = max(a["max"],v)
        elites.append({"index":e["cell"],"cell":cell,"values":values,
                       "score":e["score"],"id":e["evaluation_id"]})
    chosen = next((e["cell"] for e in elites if e["id"] == selected), None)
    return {"dimensions":dims,"capacity":capacity,"columns":cols,
            "rows":math.ceil(capacity/cols) if cols else 0,"axes":axes,
            "elites":elites,"selected":chosen,"isolate":isolate}


def geometry_payload(data, record, *, rectangles=True, centers=False, snapped=False,
                     grid=True, labels=True, contacts=True, route_index=None,
                     room=None, other=None, overlays=None):
    floor = data.get("floor")
    record = record or {}
    rs = record.get("rectangles") or []
    points = record.get("snapping") or []
    kinds = {r["room_id"]:r["room_type"] for r in rs}
    width, length = (floor["width"], floor["length"]) if floor else (0,0)
    # The floor identifies the camera; overflow extends the visible bounds.
    extent_x = max([width, *(r["x"]+r["width"] for r in rs)])
    extent_y = max([length, *(r["y"]+r["length"] for r in rs)])
    circ = record.get("scores",{}).get("circulation") or {}
    routes = circ.get("routes",[])
    route = routes[route_index]["points"] if isinstance(route_index,int) and 0<=route_index<len(routes) else []
    def label(rid):
        return str(rid).replace("_"," ").title()
    def color(rid):
        return ROOM_COLORS.get(kinds.get(rid,""),"#b0b0b0")
    return {"dimensions":[width,length], "bounds":[0,0,extent_x,extent_y],
            "floor":[width,length],"capacity":0,"axes":[],"elites":[],"selected":None,
            "available":bool(floor and rs),"evaluation_id":record.get("evaluation_id"),
            "rectangles":[{**r,"label":label(r["room_id"]),"color":color(r["room_id"]),
                "overflow":r["x"]+r["width"]>width or r["y"]+r["length"]>length} for r in rs],
            "points":[{**p,"label":label(p["room_id"]),"color":color(p["room_id"])} for p in points],
            "grid":{"x":data.get("grid",{}).get("x_positions",[]),
                    "y":data.get("grid",{}).get("y_positions",[])},
            "show_grid":grid,"show_rectangles":rectangles,"show_centers":centers,
            "show_snapped":snapped,"show_contacts":contacts,"labels":labels,
            "contacts":[p["point"] for p in circ.get("contacts",[])],
            "route":route,"room":room,"other":other,"overlays":overlays or {}}


class Canvas:
    def __init__(self,mode,on_select=None):
        self.mode=mode
        with ui.element("div").classes("t02a-canvas-shell"):
            self.canvas=ui.element("canvas").classes("t02a-native-canvas").props(
                'tabindex=0 aria-label="Interactive canvas; wheel zoom, drag pan, Home fit"')
            self.tooltip=ui.element("div").classes("t02a-canvas-tooltip")
            self.hud=ui.label().classes("t02a-canvas-hud")
        self.event_name=f"t02a_select_{self.canvas.id}"
        if on_select is not None:
            ui.on(self.event_name,lambda e:on_select(e.args))

    def send(self,data):
        payload=json.dumps(data,allow_nan=False,separators=(",",":"))
        ui.run_javascript(f"window.t02aArchive.receive(getHtmlElement({self.canvas.id}),"
            f"getHtmlElement({self.tooltip.id}),getHtmlElement({self.hud.id}),"
            f"{json.dumps(self.mode)},{json.dumps(self.event_name)},{payload})")

    def camera(self,action):
        ui.run_javascript(f"window.t02aArchive.camera(getHtmlElement({self.canvas.id}),{json.dumps(action)})")


def install():
    ui.add_head_html("<script>"+_SCRIPT+"</script>")
    ui.add_css("""
    .t02a-pane {height:100%;min-height:0;overflow:hidden;gap:8px!important;}
    .t02a-canvas-shell {position:relative;width:100%;flex:1 1 0;min-height:240px;overflow:hidden;background:#191b20;border:1px solid #414a57;border-radius:5px;}
    .t02a-native-canvas {position:absolute;inset:0;width:100%;height:100%;display:block;cursor:grab;touch-action:none;outline:none;}
    .t02a-native-canvas:active {cursor:grabbing;}
    .t02a-native-canvas:focus-visible {outline:2px solid #75beff;outline-offset:-2px;}
    .t02a-canvas-tooltip {display:none;position:absolute;pointer-events:none;z-index:3;white-space:pre-line;padding:8px 10px;background:#20262f;color:#edf2f7;border:1px solid #64748b;border-radius:5px;font-size:12px;line-height:1.4;max-width:calc(100% - 12px);}
    .t02a-canvas-hud {position:absolute;bottom:7px;left:8px;pointer-events:none;background:#191b20e8;color:#c7d1df;font-size:11px;padding:4px 8px;border-radius:4px;}
    .t02a-eval-split {display:grid;grid-template-columns:minmax(0,1.08fr) minmax(320px,1fr);gap:10px;width:100%;min-height:0;flex:1 1 0;overflow:hidden;}
    .t02a-eval-panel {min-height:0;min-width:0;height:100%;overflow-y:auto;overflow-x:hidden;flex-wrap:nowrap;}
    .t02a-eval-panel > * {flex-shrink:0;}
    .t02a-eval-split .t02a-canvas-shell {height:100%;min-height:0;}
    @media(max-width:1100px){.t02a-eval-split {grid-template-columns:1fr;grid-template-rows:minmax(240px,1fr) minmax(200px,1fr);}}
    .t02a-timeline {width:100%;flex:0 0 auto;gap:8px;align-items:center;flex-wrap:nowrap;}
    .t02a-timeline .q-slider {min-height:25px;margin:0;}
    .t02a-score-gradient {width:130px;height:8px;border-radius:3px;background:linear-gradient(90deg,#894d2f,#d18b3e,#4798d3,#3db6ad,#69d57a);}
    .t02a-empty {width:12px;height:12px;background:#153f77;border:1px solid #7186a5;border-radius:2px;}
    .t02a-setup {grid-template-columns:minmax(0,1fr) minmax(300px,420px);}
    @media(max-width:850px){.t02a-setup {grid-template-columns:1fr;}}
    """)


_SCRIPT = r"""
(() => {
  const empty = '#153f77', background = '#191b20', text = '#e1e5ec';
  const stops = [[137,77,47],[209,139,62],[71,152,211],[61,182,173],[105,213,122]];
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
        if(a.key==='hallway_spread' && cell[2]+(s.data.axes[2]?.min||0)<2) {
          value=value===0?'Not applicable':'Unreachable (fewer than 2 hallways)';
        } else {
          const [min,max]=a.range||[a.min,a.max];
          const lo=value===0?Math.min(min,a.min):min+(max-min)*value/a.bins;
          const hi=value===a.bins-1?Math.max(max,a.max):min+(max-min)*(value+1)/a.bins;
          value=lo.toFixed(2)+' to '+hi.toFixed(2);
          if(elite&&elite.values[i]!==null) value+=' · actual '+Number(elite.values[i]).toFixed(3);
        }
      } else if(a.kind==='count') value=a.min+value;
      else if(a.kind==='na') value='Not applicable';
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
    if(s.mode==='heatmap') drawHeatmap(s); else if(s.mode==='hints') drawGeometry(s); else drawParallel(s);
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
  function geometryTransform(s) {
    const [minX,minY,maxX,maxY]=s.data.bounds;
    const pad=Math.max(maxX-minX,maxY-minY)*.075;
    return {px:x=>s.x+(x-minX+pad)*s.zoom,py:y=>s.y+(maxY-y+pad)*s.zoom};
  }
  function drawGeometry(s) {
    const c=s.ctx,d=s.data;
    if(!d.available||!d.bounds?.length) {
      c.fillStyle=text;c.textAlign='center';c.font='15px sans-serif';
      c.fillText('Waiting for recorded candidates',s.w/2,s.h/2);
      s.hud.textContent='No geometry';return;
    }
    const {px,py}=geometryTransform(s), [fw,fh]=d.floor;
    const left=px(0),right=px(fw),top=py(fh),bottom=py(0);
    c.fillStyle='#222932';c.fillRect(left,top,right-left,bottom-top);
    if(d.show_grid) {
      c.strokeStyle='#36404c';c.lineWidth=.7;c.beginPath();
      for(const x of d.grid.x) {const v=px(x);c.moveTo(v,top);c.lineTo(v,bottom);}
      for(const y of d.grid.y) {const v=py(y);c.moveTo(left,v);c.lineTo(right,v);}
      c.stroke();
    }
    for(const b of (d.overlays?.boxes||[])) {
      const [x0,y0,x1,y1]=b.bounds;
      const x=px(x0),y=py(y1),w=(x1-x0)*s.zoom,h=(y1-y0)*s.zoom;
      c.save();c.fillStyle=b.color;c.strokeStyle=b.color;c.globalAlpha=b.fill??.17;
      if(b.fill!==0)c.fillRect(x,y,w,h);
      c.globalAlpha=1;c.lineWidth=1.6;c.setLineDash(b.dash?[5,4]:[]);
      c.strokeRect(x,y,w,h);c.restore();
    }
    if(d.show_rectangles) for(const r of d.rectangles) {
      const x=px(r.x),y=py(r.y+r.length),w=r.width*s.zoom,h=r.length*s.zoom;
      c.fillStyle=r.color;c.globalAlpha=.25;c.fillRect(x,y,w,h);c.globalAlpha=1;
      c.strokeStyle=r.color;c.lineWidth=1.4;c.strokeRect(x,y,w,h);
      if(r.overflow) {c.save();c.beginPath();c.rect(x,y,w,h);c.clip();
        c.fillStyle='#ea7951';c.globalAlpha=.24;
        // Tint only the portion of this rectangle outside the floor.
        if(r.x+r.width>fw)c.fillRect(Math.max(x,right),y,Math.max(0,x+w-Math.max(x,right)),h);
        if(r.y+r.length>fh)c.fillRect(x,y,w,Math.max(0,Math.min(h,top-y)));
        c.restore();}
      if(r.room_id===d.room||r.room_id===d.other) {
        c.strokeStyle='#fff';c.lineWidth=2.8;c.strokeRect(x+1,y+1,w-2,h-2);
      }
      if(d.labels&&w>42&&h>22) {
        c.font='600 12px sans-serif';c.textAlign='center';c.textBaseline='middle';
        c.fillStyle='#f1f3f6';c.fillText(r.label,x+w/2,y+h/2,Math.max(1,w-8));
        if(h>42){c.font='11px sans-serif';c.fillStyle='#cbd5e1';
          c.fillText(r.width+' × '+r.length,x+w/2,y+h/2+15,Math.max(1,w-8));}
      }
    }
    c.strokeStyle='#a4afbd';c.lineWidth=1.8;c.setLineDash([6,4]);
    c.strokeRect(left,top,right-left,bottom-top);c.setLineDash([]);
    c.fillStyle='#aeb9c9';c.textAlign='center';c.textBaseline='top';c.font='12px sans-serif';
    c.fillText('FRONT · Y = 0',(left+right)/2,bottom+8);
    if(d.show_contacts) for(const p of d.contacts) {
      c.fillStyle='#ffca66';c.beginPath();c.arc(px(p[0]),py(p[1]),3.5,0,Math.PI*2);c.fill();
    }
    if(d.route?.length>1) {
      c.beginPath();d.route.forEach((p,i)=>{if(i)c.lineTo(px(p[0]),py(p[1]));else c.moveTo(px(p[0]),py(p[1]));});
      c.strokeStyle='#4ec9b0';c.lineWidth=3;c.stroke();
    }
    for(const l of (d.overlays?.lines||[])) {
      if(l.points.length<2)continue;
      c.save();c.strokeStyle=l.color;c.lineWidth=l.width||2.5;
      c.globalAlpha=l.alpha??.9;c.setLineDash(l.dash?[6,5]:[]);
      c.beginPath();l.points.forEach((p,i)=>{if(i)c.lineTo(px(p[0]),py(p[1]));else c.moveTo(px(p[0]),py(p[1]));});
      c.stroke();c.restore();
    }
    for(const m of (d.overlays?.markers||[])) {
      c.save();c.strokeStyle=m.color;c.fillStyle=m.color;c.lineWidth=2;
      const x=px(m.point[0]),y=py(m.point[1]);
      if(m.cross){c.beginPath();c.moveTo(x-4,y-4);c.lineTo(x+4,y+4);c.moveTo(x+4,y-4);c.lineTo(x-4,y+4);c.stroke();}
      else {c.beginPath();c.arc(x,y,4,0,Math.PI*2);c.fill();}
      c.restore();
    }
    function marker(p,x,y,ghost) {
      c.beginPath();c.arc(px(x),py(y),ghost?7:5.5,0,Math.PI*2);
      c.strokeStyle=p.color;c.fillStyle=p.color;c.lineWidth=1.8;
      if(ghost)c.stroke();else {c.fill();c.strokeStyle='#191b20';c.stroke();}
      if(d.labels&&(!ghost||!d.show_snapped)&&!d.show_rectangles) {
        c.font='12px sans-serif';c.textAlign='center';c.textBaseline='bottom';
        c.strokeStyle='#191b20';c.lineWidth=3;c.strokeText(p.label,px(x),py(y)-9);
        c.fillStyle=p.color;c.fillText(p.label,px(x),py(y)-9);
      }
    }
    for(const p of d.points) {
      if(d.show_centers&&d.show_snapped) {
        c.beginPath();c.moveTo(px(p.center[0]),py(p.center[1]));c.lineTo(px(p.x),py(p.y));
        c.strokeStyle='#ccd6e4';c.lineWidth=1;c.setLineDash([3,3]);c.stroke();c.setLineDash([]);
      }
      if(d.show_centers)marker(p,p.center[0],p.center[1],true);
      if(d.show_snapped)marker(p,p.x,p.y,false);
    }
    s.hud.textContent='Evaluation #'+d.evaluation_id+' · '+Math.round(100*s.zoom/s.fit)+'% zoom · '+fw+' × '+fh+' units'+(d.rectangles.some(r=>r.overflow)?' · overflow highlighted':'');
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
        Array.from({length:Math.min(6,a.max-a.min+1)},(_,j)=>Math.round(a.min+j*(a.max-a.min)/Math.max(1,Math.min(6,a.max-a.min+1)-1))):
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
    if(s.mode==='hints') return null;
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
    if(s.mode==='hints'&&s.data.available&&s.data.bounds?.length) {
      const {px,py}=geometryTransform(s);
      const q=s.data.points.find(q=>(s.data.show_snapped&&Math.hypot(p.x-px(q.x),p.y-py(q.y))<10)||(s.data.show_centers&&Math.hypot(p.x-px(q.center[0]),p.y-py(q.center[1]))<10));
      const r=s.data.show_rectangles?s.data.rectangles.find(r=>p.x>=px(r.x)&&p.x<=px(r.x+r.width)&&p.y>=py(r.y+r.length)&&p.y<=py(r.y)):null;
      if(q){tip(s,p,q.label+'\nCenter: '+q.center.join(', ')+'\nSnapped: '+q.x+', '+q.y+'\nDisplacement: '+q.distance.toFixed(2)+' units');return;}
      if(r){tip(s,p,r.label+'\nPosition: '+r.x+', '+r.y+'\nSize: '+r.width+' × '+r.length+' units'+(r.overflow?'\nOutside floor boundary':''));return;}
      hideTip(s);return;
    }
    const index=hit(s,p);
    if(index===null) {hideTip(s);return;}
    const e=s.byIndex.get(index);
    s.hover=index;tip(s,p,cellDescription(s,decode(index,s.data.dimensions),e));schedule(s);
  }
  function mount(canvas,tooltip,hud,mode,eventName) {
    const s={canvas,tooltip,hud,mode,eventName,ctx:canvas.getContext('2d'),data:{axes:[],elites:[],dimensions:[]},
      byIndex:new Map(),sorted:[],hover:null,frame:0,drag:null,initialized:false,resetPending:true,w:0,h:0,fit:1,zoom:1,x:0,y:0};
    canvas._t02a=s;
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
      if(s.mode==='hints'&&s.data.available&&s.data.bounds?.length) {
        const {px,py}=geometryTransform(s);
        const r=s.data.show_rectangles?s.data.rectangles.find(r=>p.x>=px(r.x)&&p.x<=px(r.x+r.width)&&p.y>=py(r.y+r.length)&&p.y<=py(r.y)):null;
        const q=s.data.points.find(q=>(s.data.show_snapped&&Math.hypot(p.x-px(q.x),p.y-py(q.y))<10)||(s.data.show_centers&&Math.hypot(p.x-px(q.center[0]),p.y-py(q.center[1]))<10));
        if(r||q)emitEvent(s.eventName,{room:(r||q).room_id});
      }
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
  window.t02aArchive={
    receive(canvas,tooltip,hud,mode,eventName,data) {
      if(!canvas||!tooltip||!hud)return;
      const s=canvas._t02a||mount(canvas,tooltip,hud,mode,eventName);
      // An evaluation without geometry does not reset a previously positioned hint camera.
      if(mode==='hints'&&!data.available&&s.data.bounds?.length) {
        data.bounds=s.data.bounds;data.dimensions=s.data.dimensions;
      }
      const changed=!same(s.data.dimensions,data.dimensions);
      const extentChanged=mode==='hints'&&!same(s.data.bounds,data.bounds);
      if(extentChanged&&s.initialized&&!changed&&s.data.bounds?.length&&data.bounds?.length) {
        const old=s.data.bounds, next=data.bounds;
        const op=Math.max(old[2]-old[0],old[3]-old[1])*.075;
        const np=Math.max(next[2]-next[0],next[3]-next[1])*.075;
        s.x-=(np-op)*s.zoom;
        s.y-=(next[3]-old[3]+np-op)*s.zoom;
      }
      s.data=data;s.byIndex=new Map(data.elites.map(e=>[e.index,e]));
      s.sorted=[...data.elites].sort((a,b)=>a.score-b.score);
      if(changed||!s.initialized){s.resetPending=true;resize(s);}else if(extentChanged)resize(s);else schedule(s);
      if(s.pointer&&!s.drag&&s.initialized)hover(s,s.pointer);
    },
    camera(canvas,action) {
      const s=canvas&&canvas._t02a;if(!s)return;
      if(action==='fit')fit(s);else zoomAt(s,s.w/2,s.h/2,action==='in'?1.35:1/1.35);
    }
  };
})();
"""
