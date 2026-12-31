"""Visual-only V3 floor-plan canvas and adapter."""

from __future__ import annotations

import json

from nicegui import ui

from .evaluation.domain import Candidate, Requirements

ROOM_COLORS = {
    "bedroom": "#b99bed",
    "bathroom": "#64b5f6",
    "attached_bathroom": "#64d7cf",
    "living_room": "#e9b96e",
    "kitchen": "#e68b7e",
    "dining_room": "#d99dc2",
    "hallway": "#aeb9c4",
    "veranda": "#8dc99c",
    "garage": "#c6b98b",
}
OPENING_COLORS = {
    "door": "#e7be78",
    "passage": "#65d4ab",
    "window": "#75beff",
}
PROJECT_UNITS_PER_METER = 10


def geometry_payload(
    candidate: Candidate | None, requirements: Requirements | None, message: str = "Load a floor plan"
) -> dict:
    """Convert canonical V3 geometry to presentation values without changing it."""
    boundary = _ring(requirements.buildable.vertices) if requirements else []
    rooms = []
    openings = []
    if candidate:
        for room in candidate.rooms:
            ring = _ring(room.polygon.vertices)
            if len(ring) < 3:
                continue
            rooms.append({
                "id": room.id,
                "label": room.name or room.id.replace("_", " ").title(),
                "type": room.type.value,
                "color": ROOM_COLORS.get(room.type.value, "#b0b0b0"),
                "ring": ring,
            })
        for opening in candidate.openings:
            openings.append({
                "id": opening.id,
                "kind": opening.kind.value,
                "role": opening.role.value,
                "color": OPENING_COLORS[opening.kind.value],
                "ring": _ring(opening.segment),
                "rooms": " / ".join(opening.rooms),
            })
    points = boundary + [p for room in rooms for p in room["ring"]]
    points += [p for opening in openings for p in opening["ring"]]
    if points:
        bounds = [min(p[0] for p in points), min(p[1] for p in points),
                  max(p[0] for p in points), max(p[1] for p in points)]
    else:
        bounds = None
    return {
        "boundary": boundary,
        "rooms": rooms,
        "openings": openings,
        "bounds": bounds,
        "front": requirements.front if requirements else None,
        "message": message,
        "units_per_meter": PROJECT_UNITS_PER_METER,
    }


def _ring(points) -> list[list[float]]:
    return [[float(point.x), float(point.y)] for point in points]


class FloorPlanCanvas:
    """Canvas supports inspection and camera movement; it never edits geometry."""

    def __init__(self) -> None:
        ui.add_css("""
            .v3-canvas-shell { position: relative; width: 100%; height: clamp(430px, 68dvh, 850px);
                min-height: 360px; background: #191b20; border: 1px solid #414a57;
                border-radius: 5px; overflow: hidden; }
            .v3-plan-canvas { position: absolute; inset: 0; width: 100%; height: 100%;
                display: block; touch-action: none; cursor: grab; outline: none; }
            .v3-plan-canvas:focus-visible { outline: 2px solid #75beff; outline-offset: -2px; }
            .v3-canvas-hud { position: absolute; left: 8px; bottom: 8px; max-width: calc(100% - 16px);
                padding: 5px 8px; border-radius: 4px; background: #191b20ed;
                color: #c7d1df; font-size: 12px; pointer-events: none; }
        """)
        with ui.element("div").classes("v3-canvas-shell"):
            self.canvas = ui.element("canvas").classes("v3-plan-canvas").props(
                'tabindex=0 aria-label="Floor plan. Drag to pan, wheel to zoom, Home to fit."'
            )
            self.hud = ui.label().classes("v3-canvas-hud")
        self._data = geometry_payload(None, None)
        self.show(None, None)

    def show(self, candidate: Candidate | None, requirements: Requirements | None, message="Load a floor plan",
             *, preserve_camera: bool = False) -> None:
        self._data = geometry_payload(candidate, requirements, message)
        # Dynamic pages may create this canvas after the initial head was sent.
        # Install the renderer in the same client operation as the payload.
        ui.run_javascript(
            "if (!window.fpgV3Canvas) {" + _SCRIPT + "}\n"
            f"window.fpgV3Canvas.enqueue({self.canvas.id},{self.hud.id},"
            f"{json.dumps(self._data, allow_nan=False)},{str(preserve_camera).lower()})"
        )

    def camera(self, action: str) -> None:
        if action not in {"fit", "in", "out"}:
            raise ValueError("camera action must be 'fit', 'in' or 'out'")
        ui.run_javascript(
            f"window.fpgV3Canvas?.camera(getHtmlElement({self.canvas.id}),{json.dumps(action)})"
        )


_SCRIPT = r"""
(() => {
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  const screen=(s,x,y)=>[s.ox+x*s.scale,s.oy-y*s.scale];
  const world=(s,x,y)=>[(x-s.ox)/s.scale,(s.oy-y)/s.scale];
  function fit(s) {
    if(!s.data.bounds||!s.w||!s.h){draw(s);return;}
    const [l,b,r,t]=s.data.bounds, dx=Math.max(1,r-l),dy=Math.max(1,t-b);
    s.fit=Math.max(.001,Math.min(Math.max(1,s.w-100)/dx,Math.max(1,s.h-100)/dy));
    s.scale=s.fit;s.ox=s.w/2-(l+r)/2*s.scale;s.oy=s.h/2+(b+t)/2*s.scale;draw(s);
  }
  function zoom(s,x,y,f) {
    if(!s.data.bounds)return;
    const [wx,wy]=world(s,x,y);s.scale=clamp(s.scale*f,s.fit*.65,s.fit*12);
    s.ox=x-wx*s.scale;s.oy=y+wy*s.scale;draw(s);
  }
  function trace(s,ring,close=true) {
    if(!ring.length)return;const c=s.ctx;c.beginPath();
    ring.forEach(([x,y],i)=>{const [px,py]=screen(s,x,y);i?c.lineTo(px,py):c.moveTo(px,py);});
    if(close)c.closePath();
  }
  function inside(ring,x,y) {
    let yes=false;
    for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
      const [ax,ay]=ring[i],[bx,by]=ring[j];
      if((ay>y)!==(by>y)&&x<(bx-ax)*(y-ay)/(by-ay)+ax)yes=!yes;
    }
    return yes;
  }
  function labelPoint(ring) {
    const ys=[...new Set(ring.map(p=>p[1]))].sort((a,b)=>a-b), candidates=[];
    for(let i=0;i+1<ys.length;i++)if(ys[i+1]>ys[i])candidates.push((ys[i]+ys[i+1])/2);
    let best=null;
    for(const y of candidates){const xs=[];
      for(let i=0,j=ring.length-1;i<ring.length;j=i++){
        const [ax,ay]=ring[i],[bx,by]=ring[j];
        if((ay>y)!==(by>y))xs.push(ax+(bx-ax)*(y-ay)/(by-ay));
      }
      xs.sort((a,b)=>a-b);
      for(let i=0;i+1<xs.length;i+=2){
        const width=xs[i+1]-xs[i],x=(xs[i]+xs[i+1])/2;
        if(width<=0||!inside(ring,x,y))continue;
        let clearance=Infinity;
        for(let j=0;j<ring.length;j++){
          const [ax,ay]=ring[j],[bx,by]=ring[(j+1)%ring.length];
          const dx=bx-ax,dy=by-ay,len2=dx*dx+dy*dy;
          const t=len2?clamp(((x-ax)*dx+(y-ay)*dy)/len2,0,1):0;
          clearance=Math.min(clearance,Math.hypot(x-(ax+t*dx),y-(ay+t*dy)));
        }
        if(!best||width>best.width+1e-9||
           (Math.abs(width-best.width)<=1e-9&&clearance>best.clearance))
          best={x,y,width,clearance};
      }
    }
    return best ? [best.x,best.y] : null;
  }
  function draw(s) {
    const c=s.ctx;c.clearRect(0,0,s.w,s.h);c.fillStyle="#191b20";c.fillRect(0,0,s.w,s.h);
    const d=s.data;if(!d.bounds){s.hud.textContent=d.message||"Load a floor plan";return;}
    if(d.boundary.length>=3){trace(s,d.boundary);c.fillStyle="#252c35";c.fill();
      c.strokeStyle="#aeb9c4";c.lineWidth=2;c.stroke();}
    for(const room of d.rooms){trace(s,room.ring);c.fillStyle=room.color+(room.id===s.hover?"a0":"55");c.fill();
      c.strokeStyle=room.color;c.lineWidth=room.id===s.hover?2.5:1.5;c.stroke();
      const anchor=labelPoint(room.ring);if(!anchor)continue;
      const [x,y]=screen(s,...anchor);
      const [x0]=room.ring.reduce((a,p)=>[Math.min(a[0],p[0])],[Infinity]);
      const [x1]=room.ring.reduce((a,p)=>[Math.max(a[0],p[0])],[-Infinity]);
      c.save();trace(s,room.ring);c.clip();c.textAlign="center";c.textBaseline="middle";
      c.fillStyle="#f2f4f7";c.font="12px system-ui,sans-serif";c.fillText(room.label,x,y,Math.max(20,(x1-x0)*s.scale-8));c.restore();
    }
    for(const o of d.openings){const [[ax,ay],[bx,by]]=o.ring,[x1,y1]=screen(s,ax,ay),[x2,y2]=screen(s,bx,by);
      c.strokeStyle="#191b20";c.lineWidth=8;c.lineCap="butt";c.beginPath();c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();
      c.strokeStyle=o.color;c.lineWidth=o.kind==="window"?2:3;c.beginPath();c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();
      if(o.kind==="window"){const dx=x2-x1,dy=y2-y1,n=Math.hypot(dx,dy)||1,nx=-dy/n*2,ny=dx/n*2;
        c.beginPath();c.moveTo(x1+nx,y1+ny);c.lineTo(x2+nx,y2+ny);c.moveTo(x1-nx,y1-ny);c.lineTo(x2-nx,y2-ny);c.stroke();}
    }
    c.font="12px system-ui,sans-serif";c.textAlign="center";c.fillStyle="#aeb9c4";
    const [l,b,r,t]=d.bounds;
    if(d.boundary.length && d.front){
      const xs=d.boundary.map(p=>p[0]),ys=d.boundary.map(p=>p[1]);
      const left=Math.min(...xs),right=Math.max(...xs),bottom=Math.min(...ys),top=Math.max(...ys);
      const positions={south:[(left+right)/2,bottom,0,17],north:[(left+right)/2,top,0,-14],
        west:[left,(bottom+top)/2,-12,0],east:[right,(bottom+top)/2,12,0]};
      const opposite={south:"north",north:"south",west:"east",east:"west"};
      for(const [direction,text] of [[d.front,"FRONT " + d.front],[opposite[d.front],"BACK"]]){
        const [x,y,dx,dy]=positions[direction],point=screen(s,x,y);
        c.textAlign=dx<0?"right":dx>0?"left":"center";c.fillText(text,point[0]+dx,point[1]+dy);
      }
    }
    const extent=(r-l)/d.units_per_meter+" × "+(t-b)/d.units_per_meter+" m";
    const room=d.rooms.find(x=>x.id===s.hover);
    s.hud.textContent=[extent,d.rooms.length+" rooms",Math.round(100*s.scale/s.fit)+"% zoom",
      room?room.label+" · "+room.type:""].filter(Boolean).join(" · ");
  }
  function mount(canvas,hud) {
    const s={canvas,hud,ctx:canvas.getContext("2d"),data:{rooms:[],openings:[],boundary:[]},w:0,h:0,scale:1,fit:1,ox:0,oy:0,drag:null,hover:null};
    canvas._fpgV3=s;
    const resize=()=>{const r=canvas.getBoundingClientRect();if(!r.width||!r.height)return;
      s.w=r.width;s.h=r.height;const dpr=Math.min(window.devicePixelRatio||1,2);
      canvas.width=Math.round(r.width*dpr);canvas.height=Math.round(r.height*dpr);s.ctx.setTransform(dpr,0,0,dpr,0,0);fit(s);};
    new ResizeObserver(resize).observe(canvas);resize();
    canvas.addEventListener("wheel",e=>{e.preventDefault();const r=canvas.getBoundingClientRect();
      zoom(s,e.clientX-r.left,e.clientY-r.top,Math.exp(-e.deltaY*.002));},{passive:false});
    canvas.addEventListener("pointerdown",e=>{if(e.button!==0)return;canvas.focus({preventScroll:true});
      s.drag={x:e.clientX,y:e.clientY,ox:s.ox,oy:s.oy};canvas.setPointerCapture(e.pointerId);canvas.style.cursor="grabbing";});
    canvas.addEventListener("pointermove",e=>{const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;
      if(s.drag){s.ox=s.drag.ox+e.clientX-s.drag.x;s.oy=s.drag.oy+e.clientY-s.drag.y;draw(s);return;}
      const [wx,wy]=world(s,x,y);s.hover=[...s.data.rooms].reverse().find(q=>inside(q.ring,wx,wy))?.id||null;draw(s);});
    canvas.addEventListener("pointerup",e=>{s.drag=null;if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId);canvas.style.cursor="grab";});
    canvas.addEventListener("pointercancel",()=>{s.drag=null;canvas.style.cursor="grab";});
    canvas.addEventListener("pointerleave",()=>{s.hover=null;draw(s);});
    canvas.addEventListener("keydown",e=>{if(e.key==="Home"){e.preventDefault();fit(s);}
      else if(e.key==="+"||e.key==="=")zoom(s,s.w/2,s.h/2,1.3);else if(e.key==="-")zoom(s,s.w/2,s.h/2,1/1.3);
      else {const d={ArrowLeft:[40,0],ArrowRight:[-40,0],ArrowUp:[0,40],ArrowDown:[0,-40]}[e.key];if(d){s.ox+=d[0];s.oy+=d[1];draw(s);}}});
    return s;
  }
  const pending = new Map();
  window.fpgV3Canvas={
    enqueue(canvasId,hudId,data,keepCamera=false){
      const token=Symbol(); pending.set(canvasId,token);
      const deliver=(attempt=0)=>{
        if(pending.get(canvasId)!==token)return;
        let canvas,hud;
        try { canvas=getHtmlElement(canvasId);hud=getHtmlElement(hudId); } catch (_) {}
        if(canvas instanceof HTMLCanvasElement && hud){
          pending.delete(canvasId);
          window.fpgV3Canvas.receive(canvas,hud,data,keepCamera);
        } else if(attempt<60){requestAnimationFrame(()=>deliver(attempt+1));}
        else {pending.delete(canvasId);console.warn("Floor plan canvas did not mount",canvasId);}
      };
      deliver();
    },
    receive(canvas,hud,data,keepCamera=false){if(!canvas||!hud)return;const s=canvas._fpgV3||mount(canvas,hud);
      const hadBounds=Boolean(s.data.bounds);s.data=data;s.hover=null;
      if(keepCamera&&hadBounds&&s.w&&s.h)draw(s);else fit(s);},
    camera(canvas,action){const s=canvas?._fpgV3;if(!s)return;if(action==="fit")fit(s);else zoom(s,s.w/2,s.h/2,action==="in"?1.3:1/1.3);}
  };
})();
"""

