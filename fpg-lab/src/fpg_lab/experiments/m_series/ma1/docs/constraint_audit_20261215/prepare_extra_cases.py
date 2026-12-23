"""Prepare additional input shapes using the saved103 policy, without solving."""
import copy
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
if hasattr(os,'sched_getaffinity'):
    cpus=sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0,cpus[2:3] or cpus[:1])
from fpg_lab.foundation.configuration import read_config
from fpg_lab.experiments.m_series.ma1.runtime import Runtime
from fpg_lab.experiments.m_series.ma1 import flow
from fpg_lab.experiments.m_series.ma1.storage import ROOT,read_json

source=read_config(HERE/'inputs/103_snapshot.json')
runtime=Runtime(HERE/'extra_input_runtime')
try:
    payload=source['configuration']
    prior=runtime.store.profiles().get('audit-input-policy')
    runtime.store.save_profile('audit-input-policy',payload,expected=prior)
    requests={'average':read_config(ROOT/'requirements.average.toml'),
              'no_veranda':copy.deepcopy(source['input']['request'])}
    requests['no_veranda']['rooms']=[r for r in requests['no_veranda']['rooms'] if r['room_type']!='veranda']
    for name,request in requests.items():
        path=HERE/'inputs'/f'{name}_snapshot.json'
        snapshot=flow.prepare(runtime,request,hallway_mode='fixed' if name=='average' else 'solver',
                              hallway_count=2,hallway_min=1,hallway_max=3,
                              configuration_id='audit-input-policy',random_seed=73,
                              initial_time_limit=30,refinement_rounds=0)
        path.write_text(json.dumps(snapshot,indent=2))
        spec=snapshot['input']['specification']
        print(json.dumps({'case':name,'floor':spec['floor'],'rooms':len(spec['rooms']),
                          'source_policy':'saved103','path':str(path)}))
finally:
    runtime.close()
