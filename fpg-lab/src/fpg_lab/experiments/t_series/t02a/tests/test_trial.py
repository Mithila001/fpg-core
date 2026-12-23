import json

import pytest

from fpg_lab.experiments.t_series.t02a.config import Settings,read_config
from fpg_lab.experiments.t_series.t02a import storage
from fpg_lab.experiments.t_series.t02a.runner import run


@pytest.mark.parametrize(("save_results", "guided_percent"), [(True, 0), (False, 100)])
def test_seeded_trial_and_hint_contract(tmp_path, save_results, guided_percent):
    pytest.importorskip("ribs")
    from fpg_lab.foundation.settings import DEFAULTS

    request=json.loads((DEFAULTS/"floor_plan_template.minimal.json").read_text(encoding="utf-8"))["template_data"]
    config=read_config()
    config["seeding"]["guided_percent"]=guided_percent
    path=storage.create(tmp_path,save_results=save_results)
    result=run(request,config,Settings(evaluations=20,seconds=60,seed=42,batch_size=4),path=path)
    assert result["status"]=="completed",result["error"]
    assert result["evaluated"]==20
    assert result["save_results"]==save_results
    assert storage.read(path)["observation_ids"]==result["observation_ids"]
    assert path.exists()==save_results
    assert result["passed"]+result["provisional"]==20
    assert result["lifecycle"]["mutation"]>0
    assert result["lifecycle"]["guided_random"] == (result["lifecycle"]["random"] if guided_percent else 0)
    assert storage.read(path)["configuration"]["seeding"]["guided_percent"] == guided_percent
    assert result["elites"]
    for observation_id in result["observation_ids"]:
        record=storage.observation(path,observation_id)
        if record["parent_id"] is None:
            assert record["mutation"] == ("guided_random" if guided_percent else "random")
        s=record["scores"]
        assert 50<=s["score"]<=100 if s["passed"] else 0<=s["score"]<50
        if not s["passed"]:
            assert s["functional_score"] is None
        assert len({(p["x"],p["y"]) for p in record["snapping"]})==len(record["rectangles"])
        assert len(record["hint_map"]["points"])==len(record["rectangles"])
