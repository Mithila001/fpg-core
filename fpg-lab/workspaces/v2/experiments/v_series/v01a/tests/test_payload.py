from experiments.v_series.v01a.ui import _case_payload, _replay_frames


def _plan(room_id, openings=()):
    return {
        "boundary": {"points": [
            {"x": 0, "y": 0}, {"x": 100, "y": 0},
            {"x": 100, "y": 80}, {"x": 0, "y": 80},
        ]},
        "rooms": [{
            "id": room_id,
            "name": room_id.title(),
            "room_type": "living_room",
            "boundary": {"points": [
                {"x": 0, "y": 0}, {"x": 50, "y": 0},
                {"x": 50, "y": 40}, {"x": 0, "y": 40},
            ]},
        }],
        "openings": list(openings),
    }


def _stage(name, plan):
    return {"name": name, "data": {"result": {"floor_plan": plan}}}


def _record():
    return {
        "id": 17,
        "snapshot": {
            "core_version": "0.2.0",
            "maps": {
                "case-b": {
                    "specification": {"floor": {"width": 90, "length": 70}},
                    "project_units_per_meter": 10,
                },
            },
        },
    }


def test_uses_last_saved_stage_and_keeps_generated_openings():
    window = {
        "id": "window-1",
        "opening_type": "window",
        "start": {"x": 10, "y": 0},
        "end": {"x": 20, "y": 0},
        "connected_room_ids": ["living"],
    }
    case = {
        "name": "case-b",
        "active_specification": {"floor": {"width": 100, "length": 80}},
        "stages": [
            _stage("Initial", _plan("initial-room")),
            _stage("Post-process", _plan("living")),
            _stage("Openings", _plan("living", [window])),
        ],
    }

    payload = _case_payload(_record(), case)

    assert payload["floor"] == {"width": 100, "length": 80}
    assert [room["id"] for room in payload["rooms"]] == ["living"]
    assert [opening["id"] for opening in payload["openings"]] == ["window-1"]
    assert payload["units"] == 10
    assert len(payload["walls"]) == 4
    assert sorted(p["bottom"] for p in payload["wall_footprints"]) == [0, 0, 2.1]


def test_veranda_rooms_receive_area_labels():
    plan = _plan("veranda")
    plan["rooms"][0]["room_type"] = "veranda"
    case = {
        "name": "case-b",
        "active_specification": {"floor": {"width": 100, "length": 80}},
        "stages": [_stage("Post-process", plan)],
    }

    payload = _case_payload(_record(), case)

    assert payload["rooms"][0]["label_layout"]["area"] == 20
    assert payload["rooms"][0]["label_layout"]["regions"]


def test_falls_back_to_post_process_when_openings_stage_has_no_plan():
    case = {
        "name": "case-b",
        "active_specification": {"floor": {"width": 100, "length": 80}},
        "stages": [
            _stage("Post-process", _plan("living")),
            _stage("Openings", None),
        ],
    }

    payload = _case_payload(_record(), case)

    assert [room["id"] for room in payload["rooms"]] == ["living"]
    assert payload["openings"] == []


def test_ignores_unaccepted_openings_plan_when_case_kept_geometry_basis():
    unaccepted_openings = {
        "id": "window-1",
        "opening_type": "window",
        "start": {"x": 10, "y": 0},
        "end": {"x": 20, "y": 0},
        "connected_room_ids": ["living"],
    }
    case = {
        "name": "case-b",
        "scoring_basis": "geometry",
        "active_specification": {"floor": {"width": 100, "length": 80}},
        "stages": [
            _stage("Post-process", _plan("living")),
            _stage("Openings", _plan("living", [unaccepted_openings])),
        ],
    }

    payload = _case_payload(_record(), case)

    assert payload["openings"] == []


def test_case_without_any_saved_stage_plan_has_no_payload():
    case = {
        "name": "empty",
        "stages": [_stage("Openings", None)],
    }

    assert _case_payload({"snapshot": {}}, case) is None


def test_replay_frames_keep_successful_usable_stages_in_saved_order():
    case = {
        "name": "case-b",
        "stages": [
            {**_stage("Initial", _plan("living")),
             "data": {"result": {"status": "feasible", "floor_plan": _plan("living")}}},
            {**_stage("Refinement 1", _plan("living")),
             "data": {"result": {"status": "infeasible", "floor_plan": None}}},
            {**_stage("Post-process", _plan("living")),
             "data": {"result": {"status": "success", "floor_plan": _plan("living")}}},
        ],
    }

    frames = _replay_frames(_record(), case)

    assert [(frame["kind"], frame["name"]) for frame in frames] == [
        ("stage", "Initial"), ("stage", "Post-process"),
    ]
    assert all(frame["traffic_eligible"] is False for frame in frames)
    assert all(frame["payload"]["rooms"][0]["id"] == "living" for frame in frames)


def test_replay_includes_changed_processor_snapshots_and_keeps_final_stage():
    initial = _plan("before")
    processed = _plan("after")
    intermediate = _plan("middle")
    initial["rooms"][0]["boundary"]["points"][1]["x"] = 40
    initial["rooms"][0]["boundary"]["points"][2]["x"] = 40
    intermediate["rooms"][0]["boundary"]["points"][1]["x"] = 45
    intermediate["rooms"][0]["boundary"]["points"][2]["x"] = 45
    case = {
        "name": "case-b",
        "stages": [
            {**_stage("Initial", initial),
             "data": {"result": {"status": "feasible", "floor_plan": initial}}},
            {**_stage("Post-process", processed),
             "data": {
                 "result": {"status": "success", "floor_plan": processed},
                 "details": {"executions": [
                     {"processor_id": "grid_snap", "status": "changed",
                      "floor_plan_snapshot": intermediate},
                     {"processor_id": "veranda_expansion", "status": "no_change",
                      "floor_plan_snapshot": processed},
                     {"processor_id": "wall_extension", "status": "changed",
                      "floor_plan_snapshot": processed},
                 ]},
             }},
        ],
    }

    frames = _replay_frames(_record(), case)

    assert [(frame["kind"], frame["name"]) for frame in frames] == [
        ("stage", "Initial"), ("processor", "Grid Snap"),
        ("stage", "Wall Extension · Post-process complete"),
    ]
    assert frames[-1]["stage_name"] == "Post-process"
    assert [frame["payload"]["rooms"][0]["id"] for frame in frames] == [
        "before", "middle", "after",
    ]


def _traffic_route(source, destination, points, score=75):
    return {"source_id": source, "destination_id": destination, "points": points,
            "distance": 42, "score": score}


def test_traffic_payload_reads_completed_saved_evaluation_and_preserves_coordinates():
    from experiments.v_series.v01a.traffic import traffic_payload

    points = [[0, 0], [10, 0], [10, 10]]
    case = {"scoring": {"details": {"evaluator_results": [{
        "evaluator_key": "architectural_floor_traffic_quality", "status": "completed",
        "visualization_payload": {"rules": [{"rule": {"rule_id": "a-b"},
                                                "routes": [_traffic_route("a", "b", points)]}]},
    }]}}}
    result = traffic_payload(case, [{"id": "a", "name": "Living"}, {"id": "b", "name": "Bed"}])

    assert result["available"] is True
    assert result["routes"][0]["name"] == "Living → Bed"
    assert result["routes"][0]["points"] == points
    assert result["routes"][0]["display_points"] == points
    assert result["routes"][0]["distance"] == 42
    assert result["routes"][0]["score"] == 75


def test_traffic_payload_uses_independent_diagnostic_for_skipped_result():
    from experiments.v_series.v01a.traffic import traffic_payload

    case = {"scoring": {"details": {"evaluator_results": [{
        "evaluator_key": "architectural_floor_traffic_quality", "status": "skipped",
    }]}}, "evaluation_diagnostics": [{
        "evaluator_key": "architectural_floor_traffic_quality", "status": "completed",
        "evaluation": {"status": "completed", "visualization_payload": {"routes": [
            _traffic_route("a", "b", [[0, 0], [10, 0]])
        ]}},
    }]}

    assert traffic_payload(case, [])["available"] is True


def test_traffic_payload_reports_missing_or_incomplete_routes():
    from experiments.v_series.v01a.traffic import traffic_payload

    assert traffic_payload({}, [])["available"] is False
    case = {"scoring": {"details": {"evaluator_results": [{
        "evaluator_key": "architectural_floor_traffic_quality", "status": "completed",
        "visualization_payload": {"routes": [_traffic_route("a", "b", [[1, 2]])]},
    }]}}}
    assert traffic_payload(case, [])["message"] == "No complete walking routes were saved."


def test_shared_route_segments_are_separated_even_when_reversed():
    from experiments.v_series.v01a.traffic import traffic_payload

    routes = [_traffic_route("a", "b", [[0, 0], [10, 0], [20, 0]]),
              _traffic_route("c", "d", [[20, 0], [10, 0], [0, 0]])]
    case = {"scoring": {"details": {"evaluator_results": [{
        "evaluator_key": "architectural_floor_traffic_quality", "status": "completed",
        "visualization_payload": {"routes": routes},
    }]}}}

    result = traffic_payload(case, [])
    first, second = [route["display_points"] for route in result["routes"]]
    assert first != result["routes"][0]["points"]
    assert first[0][1] == -second[-1][1]
    assert first[-1][1] == -second[0][1]


def test_shared_wall_is_analyzed_once_and_joined():
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("left")
    right = _plan("right")["rooms"][0]
    for point in right["boundary"]["points"]:
        point["x"] += 50
    plan["rooms"].append(right)
    result = wall_payload(plan, 10)
    shared = [wall for wall in result["walls"] if wall["kind"] == "shared"]
    assert len(shared) == 1
    assert all(wall["thickness"] == 1.5 for wall in result["walls"])
    assert len(result["wall_footprints"]) == 1
    assert len(result["wall_footprints"][0]["holes"]) == 2


def test_opening_cuts_wall_at_saved_width():
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("living", [{
        "start": {"x": 10, "y": 0}, "end": {"x": 20, "y": 0},
    }])
    result = wall_payload(plan, 10)
    shape = unary_union([Polygon(p["ring"], p["holes"])
                         for p in result["wall_footprints"] if p["bottom"] == 0])
    for y in (-0.7, 0, 0.7):
        assert not shape.covers(Point(15, y))
        assert shape.covers(Point(9.9, y))
        assert shape.covers(Point(20.1, y))


def test_window_retains_sill_but_door_does_not():
    from shapely.geometry import Point, Polygon
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("living", [
        {"opening_type": "window", "start": {"x": 10, "y": 0},
         "end": {"x": 20, "y": 0}},
        {"opening_type": "door", "start": {"x": 30, "y": 0},
         "end": {"x": 40, "y": 0}},
    ])
    footprints = wall_payload(plan, 10)["wall_footprints"]
    def heights_at(x):
        return [p["height"] for p in footprints if p["bottom"] == 0
                and Polygon(p["ring"], p["holes"]).covers(Point(x, 0))]
    assert heights_at(15) == [0.9]
    assert heights_at(35) == []
    assert heights_at(25) == [2.8]


def test_veranda_and_garage_exterior_wall_visibility():
    from experiments.v_series.v01a.walls import wall_payload

    for room_type, expected in (("veranda", 0), ("garage", 3)):
        plan = _plan("outdoor")
        plan["rooms"][0]["room_type"] = room_type
        result = wall_payload(plan, 10)
        assert len(result["walls"]) == expected
        assert all(wall["ring"] != [[0, 0], [50, 0]] for wall in result["walls"])
        if room_type == "veranda":
            assert result["wall_footprints"] == []

        adjacent = _plan("living")["rooms"][0]
        for point in adjacent["boundary"]["points"]:
            point["y"] += 40
        plan["rooms"].append(adjacent)
        result = wall_payload(plan, 10)
        assert len([wall for wall in result["walls"] if wall["kind"] == "shared"]) == 1
        assert len(result["walls"]) == (4 if room_type == "veranda" else 6)


def test_garage_wall_ends_are_flat_and_rear_corners_are_joined():
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("garage")
    plan["rooms"][0]["room_type"] = "garage"
    result = wall_payload(plan, 10)
    shape = unary_union([Polygon(p["ring"], p["holes"])
                         for p in result["wall_footprints"]])
    assert shape.bounds[1] == 0
    assert shape.covers(Point(0, 0))
    assert shape.covers(Point(-0.7, 40.7))
    assert not shape.covers(Point(0, -0.1))


def test_foundation_supports_walls_and_door_thresholds():
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("living", [{
        "opening_type": "door", "start": {"x": 10, "y": 0},
        "end": {"x": 20, "y": 0},
    }])
    result = wall_payload(plan, 10)
    slab = unary_union([Polygon(p["ring"], p["holes"])
                        for p in result["foundation_footprints"]])
    assert slab.bounds == (-0.75, -0.75, 50.75, 40.75)
    assert slab.covers(Point(15, -0.7))
    assert all(slab.covers(Polygon(p["ring"], p["holes"]))
               for p in result["wall_footprints"])

    plan["rooms"][0]["room_type"] = "veranda"
    result = wall_payload(plan, 10)
    slab = Polygon(result["foundation_footprints"][0]["ring"])
    assert slab.bounds == (0, 0, 50, 40)


def test_cased_opening_arch_and_header():
    from shapely.geometry import Point, Polygon
    from experiments.v_series.v01a.walls import wall_payload

    plan = _plan("living", [{
        "opening_type": "door", "purpose": "cased_opening",
        "start": {"x": 10, "y": 0}, "end": {"x": 30, "y": 0},
    }])
    pieces = wall_payload(plan, 10)["wall_footprints"]
    def solid(x, z):
        return any(p["bottom"] <= z < p["bottom"] + p["height"]
                   and Polygon(p["ring"], p["holes"]).covers(Point(x, 0))
                   for p in pieces)
    assert not solid(20, 1.9)
    assert solid(11, 1.9)
    assert solid(20, 2.2)
    assert not solid(11, 0.5)


def test_label_regions_stay_inside_concave_room():
    from shapely.geometry import Polygon, box
    from experiments.v_series.v01a.labels import label_regions

    ring = [(0, 0), (40, 0), (40, 10), (15, 10), (15, 30), (0, 30)]
    result = label_regions(ring, 10)
    assert result["area"] == 7.0
    assert result["regions"]
    interior = Polygon(ring).buffer(-1.5, join_style=2)
    assert all(interior.covers(box(*region)) for region in result["regions"])


def test_replay_preserves_identical_successful_stages():
    plan = _plan("living")
    case = {"name": "case-b", "stages": [
        _stage("Initial", plan), _stage("Refinement 1", plan),
        _stage("Refinement 2", plan), _stage("Post-process", plan),
    ]}
    assert [frame["name"] for frame in _replay_frames(_record(), case)] == [
        "Initial", "Refinement 1", "Refinement 2", "Post-process",
    ]
