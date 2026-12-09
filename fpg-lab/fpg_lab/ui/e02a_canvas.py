"""E02A-only interactive hint-map editor (no dependency on T-series trials)."""

import json

from nicegui import ui

from fpg_lab.visualization.figures import ROOM_COLORS


def install():
    ui.add_head_html("<script>" + _SCRIPT + "</script>")
    ui.add_css("""
            .e02a-workspace {
                display: grid; grid-template-columns: minmax(280px, 330px) minmax(0, 1fr);
                width: 100%; gap: 12px; align-items: stretch;
            }
            .e02a-canvas-panel { min-width: 0; display: flex; flex-direction: column; }
            .e02a-canvas-shell {
                position: relative; width: 100%; flex: 1 1 0;
                min-height: clamp(400px, 65dvh, 850px);
                background: #191b20; border: 1px solid #414a57;
                border-radius: 5px; overflow: hidden;
            }
            .e02a-hint-canvas {
                position: absolute; inset: 0; width: 100%; height: 100%;
                display: block; touch-action: none; cursor: grab; outline: none;
            }
            .e02a-hint-canvas:focus-visible { outline: 2px solid #75beff; outline-offset: -2px; }
            .e02a-canvas-hud {
                position: absolute; bottom: 8px; left: 8px; right: 8px;
                width: fit-content; max-width: calc(100% - 16px); pointer-events: none;
                background: #191b20ed; color: #c7d1df; font-size: 12px;
                padding: 5px 8px; border-radius: 4px;
            }
            @media (max-width: 850px) {
                .e02a-workspace { grid-template-columns: 1fr; }
                .e02a-canvas-shell { min-height: 400px; }
            }
    """)


class HintCanvas:
    def __init__(self, on_change):
        with ui.element("div").classes("e02a-canvas-shell"):
            self.canvas = ui.element("canvas").classes("e02a-hint-canvas").props(
                'tabindex=0 aria-label="Hint map editor. Select a room and use arrow keys '
                'to move it; wheel zoom; drag the background to pan; Home fits the floor."'
            )
            self.hud = ui.label().classes("e02a-canvas-hud")
        self.event_name = f"e02a_edit_{self.canvas.id}"
        ui.on(self.event_name, lambda event: on_change(event.args))

    def _call(self, method, *args):
        parameters = ",".join(json.dumps(arg, allow_nan=False) for arg in args)
        ui.run_javascript(
            f"window.e02aHintEditor.{method}(getHtmlElement({self.canvas.id})"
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
        ui.run_javascript(
            f"window.e02aHintEditor.receive(getHtmlElement({self.canvas.id}),"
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
  function fit(s) {
    if (!s.data.floor || !s.w || !s.h) {schedule(s);return;}
    const {width,length}=s.data.floor;
    s.fit=Math.max(.001, Math.min(Math.max(1,s.w-112)/width, Math.max(1,s.h-104)/length));
    s.scale=s.fit;
    s.ox=(s.w-width*s.scale)/2;
    s.oy=(s.h+length*s.scale)/2;
    schedule(s);
  }
  function contain(s) {
    if (!s.data.floor) return;
    const {width,length}=s.data.floor;
    const margin=40;
    s.ox=clamp(s.ox, margin-width*s.scale, Math.max(margin,s.w-margin));
    s.oy=clamp(s.oy, margin, Math.max(margin,s.h-margin)+length*s.scale);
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
      message:"",locked:false};
    canvas._e02a=s;
    const observer=new ResizeObserver(()=>resize(s));observer.observe(canvas);
    canvas.addEventListener("wheel",e=>{
      e.preventDefault();const [x,y]=local(s,e);
      zoom(s,x,y,Math.exp(-clamp(e.deltaY*(e.deltaMode===1?16:1),-250,250)*.0025));
    },{passive:false});
    canvas.addEventListener("pointerdown",e=>{
      if (s.locked||!s.data.floor||e.button!==0||s.drag) return;
      canvas.focus({preventScroll:true});
      const [x,y]=local(s,e), room=hit(s,x,y);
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
        s.hover=hit(s,x,y);s.message="";
        canvas.style.cursor=s.hover!==null?"move":"grab";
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
    canvas.addEventListener("pointerleave",()=>{s.hover=null;schedule(s);});
    canvas.addEventListener("keydown",e=>{
      if (e.key==="Home") {e.preventDefault();fit(s);return;}
      if (e.key==="+"||e.key==="="||e.key==="-") {
        e.preventDefault();zoom(s,s.w/2,s.h/2,e.key==="-"?1/1.35:1.35);return;
      }
      const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,1],ArrowDown:[0,-1]};
      if (moves[e.key]) {e.preventDefault();nudge(s,...moves[e.key]);}
    });
    return s;
  }
  window.e02aHintEditor={
    receive(canvas,hud,eventName,data) {
      if (!canvas||!hud) return;
      const s=canvas._e02a||mount(canvas,hud,eventName);
      s.data=data;s.room=null;s.hover=null;s.drag=null;s.message="";
      if (!s.w) resize(s);else fit(s);
    },
    camera(canvas,action) {
      const s=canvas?._e02a;if (!s) return;
      if (action==="fit") fit(s);else zoom(s,s.w/2,s.h/2,action==="in"?1.35:1/1.35);
    },
    selectRoom(canvas,room) {
      const s=canvas?._e02a;if (!s) return;
      s.room=s.data.points.some(p=>p.room===room)?room:null;s.message="";schedule(s);
    },
    nudge(canvas,dx,dy) {const s=canvas?._e02a;if(s)nudge(s,dx,dy);},
    lock(canvas,locked) {const s=canvas?._e02a;if(s){s.locked=locked;if(locked)s.drag=null;schedule(s);}}
  };
})();
"""
