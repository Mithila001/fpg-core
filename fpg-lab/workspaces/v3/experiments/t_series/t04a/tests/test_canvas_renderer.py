"""Exercise real client canvas drawing without a browser or a new dependency."""

import shutil
import subprocess

import pytest

from infrastructure.visualization import _SCRIPT


def test_canvas_renders_polygon_labels_and_first_candidate_after_empty_state():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is optional for the client-side canvas smoke test")
    harness = r"""
const labels = [];
const context = new Proxy({fillText(text){labels.push(text)}}, {
  get(target,key){return target[key] || (()=>{})}
});
global.window = {devicePixelRatio:1};
global.ResizeObserver = class {observe(){}};
const canvas = {
  getContext:()=>context, getBoundingClientRect:()=>({width:640,height:480}),
  addEventListener(){}, style:{}
};
const hud = {textContent:""};
"""
    scenario = r"""
window.fpgV3Canvas.receive(canvas,hud,{rooms:[],openings:[],boundary:[],bounds:null,message:"Waiting"});
if(hud.textContent!=="Waiting") throw Error("missing empty state");
const ring=[[0,0],[40,0],[40,30],[0,30]];
const data={rooms:[{id:"living",label:"Living room",color:"#e9b96e",ring,type:"living_room"}],
  openings:[],boundary:ring,bounds:[0,0,40,30],units_per_meter:10,front:"south"};
window.fpgV3Canvas.receive(canvas,hud,data,true);
if(!labels.includes("Living room")) throw Error("room label missing");
if(!hud.textContent.includes("1 rooms") || canvas._fpgV3.scale<=1) throw Error("first candidate did not fit");
window.fpgV3Canvas.camera(canvas,"in");
window.fpgV3Canvas.camera(canvas,"fit");
"""
    completed = subprocess.run([node, "-e", harness + _SCRIPT + scenario], capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
