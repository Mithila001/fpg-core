"""Interactive room-footprint canvas."""

import json

from nicegui import ui

from fpg_lab.visualization.figures import ROOM_COLORS


class Canvas:
    def __init__(self, on_move, on_select):
        self.element = ui.element("canvas").classes("t03a-canvas").style(
            "background: #191b20; touch-action: none;")
        self.event = f"t03a_move_{self.element.id}"
        ui.on(self.event, lambda event: on_move(event.args))
        self.select_event = f"t03a_select_{self.element.id}"
        ui.on(self.select_event, lambda event: on_select(event.args))

    def send(self, spec, rooms):
        items = []
        for room in rooms:
            coords = list(room.axis.coords) if room.axis.geom_type == "LineString" else [(room.x, room.y)]
            items.append({"id": room.room_id, "x": room.x, "y": room.y, "axis": coords,
                          "radius": room.radius, "color": ROOM_COLORS.get(room.room_type, "#b0b0b0")})
        data = {"width": spec.floor.width, "length": spec.floor.length, "rooms": items}
        ui.run_javascript(f"window.t03aCanvas(getHtmlElement({self.element.id}),"
                          f"{json.dumps(self.event)},{json.dumps(self.select_event)},"
                          f"{json.dumps(data, allow_nan=False)})")


def install():
    ui.add_head_html("<script>" + SCRIPT + "</script>")


SCRIPT = r"""
window.t03aCanvas = (canvas, eventName, selectEvent, data) => {
  canvas._data = data;
  canvas._eventName = eventName;
  canvas._selectEvent = selectEvent;
  const draw = () => {
    const d = canvas._data, rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(rect.width * devicePixelRatio));
    canvas.height = Math.max(1, Math.round(rect.height * devicePixelRatio));
    const ctx = canvas.getContext('2d');
    if (!canvas._camera && rect.width > 0 && rect.height > 0) {
      const scale = Math.max(.01, Math.min((rect.width-80)/d.width, (rect.height-80)/d.length));
      canvas._camera = {scale, x: (rect.width-d.width*scale)/2, y: (rect.height-d.length*scale)/2};
    }
    if (!canvas._camera) return;
    const s = canvas._camera.scale*devicePixelRatio;
    const ox = canvas._camera.x*devicePixelRatio, oy = canvas._camera.y*devicePixelRatio;
    canvas._transform = {s, ox, oy};
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#242b34'; ctx.fillRect(ox, oy, d.width*s, d.length*s);
    ctx.beginPath(); ctx.strokeStyle = '#44505e'; ctx.lineWidth = devicePixelRatio;
    for (let x=10; x<d.width; x+=10) { ctx.moveTo(ox+x*s, oy); ctx.lineTo(ox+x*s, oy+d.length*s); }
    for (let y=10; y<d.length; y+=10) { ctx.moveTo(ox, oy+y*s); ctx.lineTo(ox+d.width*s, oy+y*s); }
    ctx.stroke();
    ctx.strokeStyle = '#bcc8d5'; ctx.lineWidth = 2 * devicePixelRatio;
    ctx.strokeRect(ox, oy, d.width*s, d.length*s);
    for (const room of d.rooms) {
      ctx.beginPath();
      room.axis.forEach((p, i) => {
        const x = ox + p[0]*s, y = oy + (d.length-p[1])*s;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      if (room.axis.length === 1) ctx.lineTo(ox + room.x*s + .01, oy + (d.length-room.y)*s);
      ctx.lineWidth = room.radius*2*s; ctx.lineCap = 'round';
      ctx.strokeStyle = room.color; ctx.globalAlpha = .65; ctx.stroke(); ctx.globalAlpha = 1;
      ctx.fillStyle = '#fff'; ctx.font = (12*devicePixelRatio)+'px sans-serif';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(room.id, ox + room.x*s, oy + (d.length-room.y)*s);
    }
  };
  if (!canvas._installed) {
    canvas._installed = true;
    canvas.addEventListener('wheel', e => {
      e.preventDefault();
      if (!canvas._camera) return;
      const rect = canvas.getBoundingClientRect(), camera = canvas._camera;
      const x = e.clientX-rect.left, y = e.clientY-rect.top;
      const scale = Math.max(.05, Math.min(50, camera.scale * Math.exp(-e.deltaY * .001)));
      const factor = scale / camera.scale;
      camera.x = x-(x-camera.x)*factor; camera.y = y-(y-camera.y)*factor;
      camera.scale = scale; draw();
    }, {passive:false});
    canvas.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      const rect = canvas.getBoundingClientRect(), t = canvas._transform, d = canvas._data;
      const x = ((e.clientX-rect.left)*devicePixelRatio-t.ox)/t.s;
      const y = d.length-((e.clientY-rect.top)*devicePixelRatio-t.oy)/t.s;
      canvas._drag = [...d.rooms].reverse().find(r => {
        if (r.axis.length === 1) return Math.hypot(r.x-x,r.y-y) <= r.radius;
        const a=r.axis[0], b=r.axis[1], dx=b[0]-a[0], dy=b[1]-a[1];
        const t=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)));
        return Math.hypot(x-a[0]-t*dx,y-a[1]-t*dy) <= r.radius;
      });
      if (canvas._drag) {
        canvas._dragOffset = {x: x-canvas._drag.x, y: y-canvas._drag.y};
        emitEvent(canvas._selectEvent, {room_id: canvas._drag.id});
      }
      else canvas._panning = {x: e.clientX, y: e.clientY};
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener('pointermove', e => {
      if (canvas._panning) {
        canvas._camera.x += e.clientX-canvas._panning.x; canvas._camera.y += e.clientY-canvas._panning.y;
        canvas._panning = {x:e.clientX, y:e.clientY}; draw(); return;
      }
      if (!canvas._drag) return;
      const rect = canvas.getBoundingClientRect(), t = canvas._transform, d = canvas._data, r = canvas._drag;
      const x = Math.max(0, Math.min(d.width, ((e.clientX-rect.left)*devicePixelRatio-t.ox)/t.s-canvas._dragOffset.x));
      const y = Math.max(0, Math.min(d.length, d.length-((e.clientY-rect.top)*devicePixelRatio-t.oy)/t.s-canvas._dragOffset.y));
      r.axis = r.axis.map(p => [p[0]+x-r.x, p[1]+y-r.y]); r.x=x; r.y=y; draw();
    });
    const finish = () => {
      canvas._panning = null;
      if (!canvas._drag) return;
      const r = canvas._drag; canvas._drag = null;
      emitEvent(canvas._eventName, {room_id:r.id, x:r.x, y:r.y});
    };
    canvas.addEventListener('pointerup', finish);
    canvas.addEventListener('pointercancel', finish);
    new ResizeObserver(draw).observe(canvas);
  }
  draw();
};
"""
