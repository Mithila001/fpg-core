import json
from pathlib import Path

import pytest

from fpg_lab.t_series.t02a.config import Settings,read_config
from fpg_lab.t_series.t02a import storage
from fpg_lab.t_series.t02a.runner import run


@pytest.mark.parametrize("save_results", [True, False])
def test_seeded_trial_and_hint_contract(tmp_path, save_results):
    pytest.importorskip("ribs")
    lab=Path(__file__).resolve().parents[4]
    request=json.loads((lab/"seed/floor_plan_template.minimal.json").read_text(encoding="utf-8"))["template_data"]
    config=read_config()
    path=storage.create(tmp_path,save_results=save_results)
    result=run(request,config,Settings(evaluations=20,seconds=60,seed=42,batch_size=4),path=path)
    assert result["status"]=="completed",result["error"]
    assert result["evaluated"]==20
    assert result["save_results"]==save_results
    assert storage.read(path)["offsets"]==result["offsets"]
    assert path.exists()==save_results
    assert result["passed"]+result["provisional"]==20
    assert result["lifecycle"]["mutation"]>0
    assert result["elites"]
    for offset in result["offsets"]:
        record=storage.observation(path,offset)
        s=record["scores"]
        assert 50<=s["score"]<=100 if s["passed"] else 0<=s["score"]<50
        if not s["passed"]:
            assert s["functional_score"] is None
        assert len({(p["x"],p["y"]) for p in record["snapping"]})==len(record["rectangles"])
        assert len(record["hint_map"]["points"])==len(record["rectangles"])
