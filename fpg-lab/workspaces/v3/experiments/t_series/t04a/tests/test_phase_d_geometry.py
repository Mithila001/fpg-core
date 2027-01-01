import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from infrastructure.evaluation.policy import load_policy_file
from infrastructure.evaluation.spatial_analysis.geometry import qualifying_rectangle
from infrastructure.evaluation.spatial_analysis.openings import minimum_wall_end_clearance
from infrastructure.evaluation.spatial_analysis.opening_geometry import analyze_openings
from infrastructure.evaluation.spatial_analysis.recesses import analyze_recesses
from infrastructure.evaluation.spatial_analysis.rooms import analyze_rooms
from infrastructure.evaluation.spatial_analysis.exposure import analyze_exposure


ROOT = Path(__file__).resolve().parents[1]


def test_usable_union_covers_l_room_and_exposes_residual_extension():
    l_room = Polygon([(0, 0), (40, 0), (40, 15), (15, 15), (15, 40), (0, 40)])
    measured = analyze_rooms({"l": l_room})["l"].usable_regions(12, 12)
    assert measured.complete and measured.largest is not None
    assert measured.coverage > 0.7

    narrow_extension = unary_union((box(0, 0, 30, 30), box(30, 0, 34, 60)))
    room = analyze_rooms({"wing": narrow_extension})["wing"]
    result = room.usable_regions(20, 20)
    assert result.complete and result.largest is not None
    assert result.coverage < 1 and result.residual.area > 0
    assert room.usable_regions(20, 20) is result


def test_asymmetric_usable_dimensions_keep_breadth_and_depth_independent():
    shape = box(0, 0, 22, 12)
    witness, complete = qualifying_rectangle(shape, 20, 10, allow_rotation=True)
    assert complete and witness == (0.0, 0.0, 22.0, 12.0)
    witness, complete = qualifying_rectangle(shape, 13, 20, allow_rotation=True)
    assert complete and witness is None


def test_recess_policy_checks_mouth_internal_width_depth_and_nesting():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    # Wide mouth followed by a narrow section: mouth-only checks would miss this.
    narrow_inner = box(0, 0, 100, 100).difference(
        unary_union((box(20, 0, 80, 15), box(46, 15, 54, 45))))
    result = analyze_recesses(narrow_inner, policy)
    assert any(item.code == "RECESS_SECTION_TOO_NARROW" for item in result.findings)
    assert result.measurements["pockets"][0]["mouth_width"] == 60

    narrow_mouth = box(0, 0, 100, 100).difference(box(46, 0, 54, 25))
    result = analyze_recesses(narrow_mouth, policy)
    assert any(item.code == "RECESS_MOUTH_TOO_NARROW" for item in result.findings)

    nested = box(0, 0, 100, 100).difference(
        unary_union((box(20, 0, 80, 20), box(30, 20, 70, 40))))
    result = analyze_recesses(nested, policy)
    assert any(item.code == "RECESS_NESTING_LIMIT_EXCEEDED" for item in result.findings)


def test_v2_and_v3_recess_sweep_agree_on_representative_section_geometry(monkeypatch):
    # Load V2's standalone sweep without importing the V2 package into V3.
    source = ROOT.parents[4] / "workspaces" / "v2" / "core" / "fpg_core" / "geometry_analysis" / "recesses.py"
    if not source.is_file():
        pytest.skip("V2 reference workspace is not present")
    spec = spec_from_file_location("fpg_v2_recesses_reference", source)
    assert spec and spec.loader
    legacy = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, legacy)
    spec.loader.exec_module(legacy)

    footprint = box(0, 0, 100, 100).difference(
        unary_union((box(20, 0, 80, 20), box(30, 20, 70, 40))))
    from infrastructure.evaluation.spatial_analysis._recess_detection import detect_recesses

    old = legacy.detect_recesses(footprint, 1e-7, include_section_entrances=True)
    current = detect_recesses(footprint, 1e-7, include_section_entrances=True)
    assert len(old) == len(current) == 1
    assert old[0].entrance.equals(current[0].entrance)
    assert old[0].depth == current[0].depth
    assert old[0].branch_count == current[0].branch_count
    assert [(s.width, s.depth, s.level, s.direction) for s in old[0].sections] == [
        (s.width, s.depth, s.level, s.direction) for s in current[0].sections]


def test_opening_end_clearance_handles_centered_off_center_and_endpoint_cases():
    wall = box(0, 0, 40, 10)
    centered, _ = minimum_wall_end_clearance(LineString([(15, 0), (25, 0)]), (("r", wall),))
    off_center, _ = minimum_wall_end_clearance(LineString([(5, 0), (15, 0)]), (("r", wall),))
    endpoint, _ = minimum_wall_end_clearance(LineString([(0, 0), (10, 0)]), (("r", wall),))
    assert centered == 15
    assert off_center == 5
    assert endpoint == 0


def test_opening_analysis_separates_overlaps_and_window_spacing():
    from infrastructure.evaluation.domain import Candidate, Opening, OpeningKind, OpeningRole, Point2

    def opening(identifier, kind, x0, x1):
        return Opening(identifier, kind, OpeningRole.DAYLIGHT if kind == OpeningKind.WINDOW else OpeningRole.CONNECTION,
                       (Point2(x0, 0), Point2(x1, 0)), ("room",))

    first = opening("first", OpeningKind.WINDOW, 2, 8)
    second = opening("second", OpeningKind.WINDOW, 12, 18)
    overlap = opening("overlap", OpeningKind.WINDOW, 7, 13)
    measured = analyze_openings(Candidate((), (first, second, overlap)), {"room": box(0, -10, 30, 10)},
                                {"first", "second", "overlap"})
    assert measured.overlaps == (("first", "overlap", 1.0), ("second", "overlap", 1.0))
    assert measured.spacing == (("first", "second", 4.0),)


def test_exposure_distinguishes_fragmented_span_and_front_orientation():
    room = box(0, 0, 40, 20)
    neighbors = {"a": box(0, -10, 10, 0), "b": box(20, -10, 30, 0)}
    shapes = {"room": room, **neighbors}
    footprint = unary_union(tuple(shapes.values()))
    measured = analyze_exposure(shapes, footprint, "west")["room"]
    assert dict(measured.directional)["south"] == 20
    assert dict(measured.directional_longest)["south"] == 10
    assert measured.front_setback == 0
    assert measured.rear_setback == 0


def test_recess_branch_limit_is_independent_of_section_nesting(monkeypatch):
    from types import SimpleNamespace
    from infrastructure.evaluation.spatial_analysis import recesses

    policy = load_policy_file(ROOT / "configuration.default.toml")
    section = SimpleNamespace(width=20, depth=10, level=1, parents=(), direction=(0, 1),
                              polygon=box(0, 0, 20, 10), entrance=LineString([(0, 0), (20, 0)]))
    recess = SimpleNamespace(entrance=section.entrance, sections=(section,), depth=10,
                             polygon=section.polygon, branch_count=2, direction=(0, 1))
    monkeypatch.setattr(recesses, "detect_recesses", lambda *args, **kwargs: (recess,))
    result = recesses.analyze_recesses(box(0, 0, 100, 100), policy)
    assert result.status == "fail"
    assert {finding.code for finding in result.findings} == {"RECESS_BRANCH_LIMIT_EXCEEDED"}


def test_branched_and_perpendicular_recesses_enforce_section_policy():
    policy = load_policy_file(ROOT / "configuration.default.toml")
    branched = box(0, 0, 100, 100).difference(unary_union((
        box(20, 0, 80, 20), box(25, 20, 40, 50), box(60, 20, 75, 50))))
    result = analyze_recesses(branched, policy)
    assert result.measurements["pockets"][0]["branch_count"] == 2
    assert "RECESS_BRANCH_LIMIT_EXCEEDED" in {finding.code for finding in result.findings}
    perpendicular = box(0, 0, 100, 100).difference(unary_union((
        box(40, 0, 60, 50), box(60, 30, 85, 50))))
    result = analyze_recesses(perpendicular, policy)
    sections = result.measurements["pockets"][0]["sections"]
    assert len({tuple(section["direction"]) for section in sections}) > 1
    assert any(finding.code == "RECESS_SECTION_TOO_DEEP" for finding in result.findings)
