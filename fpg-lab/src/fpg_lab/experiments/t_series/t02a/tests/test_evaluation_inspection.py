"""Focused checks of recorded route visibility and candidate selection."""
from dataclasses import asdict
from types import SimpleNamespace

from fpg_lab.experiments.t_series.t02a import storage
from fpg_lab.experiments.t_series.t02a.candidate_selection import ranked_candidates
from fpg_lab.experiments.t_series.t02a.config import read_config
from fpg_lab.experiments.t_series.t02a.evaluation_inspection import METHODS, evaluate_view
from fpg_lab.experiments.t_series.t02a.geometry import Rectangle
from fpg_lab.experiments.t_series.t02a.scoring import evaluate, group_score, spatial_score


def _candidate():
    # Two bedrooms are reachable from the entrance; one is separated.
    rs=(Rectangle("v","veranda",0,0,30,10),
        Rectangle("l","living_room",0,10,30,10),
        Rectangle("b1","bedroom",0,20,10,10),
        Rectangle("b2","bedroom",10,20,10,10),
        Rectangle("b3","bedroom",30,40,10,10))
    config=read_config()
    spec=SimpleNamespace(floor=SimpleNamespace(width=40,length=50),room_relations=())
    scores=evaluate(rs,spec,config)
    assert scores["passed"]
    return rs,{"floor":{"width":40,"length":50},"configuration":config}, {
        "evaluation_id":1,"rectangles":[asdict(r) for r in rs],"scores":scores}


def test_all_three_bedrooms_have_entrance_requests():
    _,data,record=_candidate()
    view=evaluate_view(data,record,"circulation","entrance access")
    bedrooms={i["room"]:i for i in view["items"] if i["room"].startswith("b")}
    assert set(bedrooms)=={"b1","b2","b3"}
    assert bedrooms["b1"]["value"]!="Unreachable"
    assert bedrooms["b2"]["value"]!="Unreachable"
    assert bedrooms["b3"]["value"]=="Unreachable"
    assert bedrooms["b3"]["lines"][0]["dash"] is True
    assert len(evaluate_view(data,record,"circulation","unreachable")["items"])>=1


def test_each_evaluator_has_recorded_score_and_diagnostics_are_read_only():
    rs,data,record=_candidate()
    cfg=data["configuration"]
    before=record["scores"]["score"]
    for method in METHODS:
        result=evaluate_view(data,record,method,relations=([],"Recorded"))
        assert result["score"] is not None
        assert 0<=result["score"]<=1
    assert record["scores"]["score"]==before
    group=[]
    assert group_score(rs,cfg["groups"],diagnostics=group)==group_score(rs,cfg["groups"])
    spatial={}
    assert spatial_score(rs,40,50,cfg["spatial"]["weights"],diagnostics=spatial)==spatial_score(
        rs,40,50,cfg["spatial"]["weights"])


def test_provisional_functional_view_is_skipped():
    _,data,record=_candidate()
    record["scores"]["functional"]=None
    result=evaluate_view(data,record,"circulation")
    assert result["score"] is None
    assert result["items"]==[]


def test_legacy_passing_index_and_ranked_filters(tmp_path):
    path=storage.create(tmp_path)
    offsets=[]
    for i,score,passed,cell in [(1,49.,False,0),(2,70.,True,1),(3,82.,True,1),(4,77.,True,2)]:
        offsets.append(storage.append(path,{"evaluation_id":i,"scores":{"score":score,"passed":passed},"cell":cell}))
    legacy={"offsets":offsets,"elites":[{"evaluation_id":3,"score":82.,"passed":True,"cell":1},
        {"evaluation_id":4,"score":77.,"passed":True,"cell":2},
        {"evaluation_id":1,"score":49.,"passed":False,"cell":0}]}
    passing=storage.passing_index(path,legacy)
    assert [r["evaluation_id"] for r in passing]==[2,3,4]
    assert [r["evaluation_id"] for r in ranked_candidates(legacy,"passing_all",passing)]==[3,4,2]
    assert [r["evaluation_id"] for r in ranked_candidates(legacy,"passing_archive",passing)]==[3,4]
    assert [r["evaluation_id"] for r in ranked_candidates(legacy,"archive",passing)]==[3,4,1]
    modern={**legacy,"passing_candidates":passing}
    assert storage.passing_index(path,modern)==passing
