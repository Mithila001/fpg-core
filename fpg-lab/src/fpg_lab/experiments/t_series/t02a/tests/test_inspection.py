from fpg_lab.experiments.t_series.t02a.inspection import inspect_sequence,pair_relation


def test_recorded_sequence_explanation():
    record={"first":["a","b","c"],"second":["a","c","b"],"mutation":"swap",
            "parent_id":1,"genome":[0,0,.5,.25],
            "rectangles":[
                {"room_id":"a","room_type":"living_room","x":4,"y":3,"width":10,"length":10},
                {"room_id":"b","room_type":"bedroom","x":14,"y":3,"width":10,"length":10},
                {"room_id":"c","room_type":"hallway","x":14,"y":13,"width":10,"length":12}]}
    info=inspect_sequence(record)
    assert info["offset"]==[4,3]
    assert info["span"]==[20,22]
    assert info["rows"][2]["y_sources"]==["b"]
    assert pair_relation(info,"a","b")["axis"]=="X"
    assert pair_relation(info,"c","b")["axis"]=="Y"
