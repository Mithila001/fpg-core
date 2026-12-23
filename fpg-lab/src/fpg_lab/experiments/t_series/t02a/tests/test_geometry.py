from random import Random
from types import SimpleNamespace

from fpg_lab.experiments.t_series.t02a.geometry import Rectangle, decode_sequences, Encoding
from fpg_lab.experiments.t_series.t02a.scoring import shared_wall, boundary_score, spatial_score, Circulation


def test_sequence_pair_relations_and_nonoverlap():
    rng=Random(42)
    ids=list(range(12))
    for _ in range(100):
        a,b=rng.sample(ids,len(ids)),rng.sample(ids,len(ids))
        sizes={i:(rng.randint(1,40),rng.randint(1,40)) for i in ids}
        p=decode_sequences(a,b,sizes)
        rank={i:j for j,i in enumerate(b)}
        for k,i in enumerate(a):
            for j in a[k+1:]:
                if rank[i]<rank[j]:
                    assert p[i][0]+sizes[i][0]<=p[j][0]
                else:
                    assert p[i][1]+sizes[i][1]<=p[j][1]


def test_portal_uses_shared_segment_not_full_wall():
    a=Rectangle("a","bedroom",0,0,20,30)
    b=Rectangle("b","hallway",20,10,10,10)
    assert shared_wall(a,b)==(10,(20,15))
    c=Rectangle("c","living_room",20,30,10,10)
    assert shared_wall(a,c) is None


def test_transit_restriction_and_hallway_route():
    a=Rectangle("a","bedroom",0,0,10,10)
    b=Rectangle("b","bedroom",10,0,10,10)
    c=Rectangle("c","bathroom",20,0,10,10)
    settings={"minimum_shared_wall":8,"public_crossing_penalty":5,"kitchen_crossing_penalty":15}
    assert not Circulation((a,b,c),(),settings).route("a","c")["reachable"]
    b=Rectangle("b","hallway",10,0,10,10)
    route=Circulation((a,b,c),(),settings).route("a","c")
    assert route["reachable"]
    assert route["distance"]==20
    assert route["points"]==[(5.,5.),(10,5.),(20,5.),(25.,5.)]


def test_enclosed_dead_space_and_boundary():
    rs=(Rectangle("a","living_room",0,0,30,10),
        Rectangle("b","living_room",0,20,30,10),
        Rectangle("c","living_room",0,10,10,10),
        Rectangle("d","living_room",20,10,10,10))
    assert boundary_score(rs,30,30)==(1.,True)
    assert boundary_score(rs,20,30)[1] is False
    _,details=spatial_score(rs,30,30,{"compactness":1,"coverage":1,"dead_space":1})
    assert details["enclosed_gap_area"]==100
