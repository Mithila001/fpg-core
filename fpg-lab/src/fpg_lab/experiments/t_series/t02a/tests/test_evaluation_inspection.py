"""Focused checks of recorded route visibility and candidate selection."""
from dataclasses import asdict
from types import SimpleNamespace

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


def test_ranked_filters():
    failed = {"evaluation_id": 1, "score": 49.0, "passed": False}
    historical = {"evaluation_id": 2, "score": 70.0, "passed": True}
    best = {"evaluation_id": 3, "score": 82.0, "passed": True}
    second = {"evaluation_id": 4, "score": 77.0, "passed": True}
    data = {"elites": [best, second, failed], "passing_candidates": [historical, best, second]}
    assert ranked_candidates(data, "passing_all") == [best, second, historical]
    assert ranked_candidates(data, "passing_archive") == [best, second]
    assert ranked_candidates(data, "archive") == [best, second, failed]
