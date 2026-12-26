"""Read-only layout diagnostics; match initial/refinement profiles separately.

Performs no CP-SAT solves, post-processing or opening generation.
"""
from __future__ import annotations
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[7]
if hasattr(os,'sched_getaffinity'):
    available=sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0,available[2:3] or available[:1])
from shapely.geometry import box
from fpg_core.geometry_analysis import directional_exposure


def case_key(record):
    a=record['arguments']
    return (Path(a['snapshot']).name if a.get('snapshot') else a.get('preset'),
            a['seed'],a['workers'],a['seconds'],a.get('refine_from'))


def geometry_metrics(record):
    if not record.get('solved'):
        return None
    scale=record['effective_profile']['preparation']['coordinate_scale']
    rooms={room['id']:room for room in record['floor_plan']['rooms']}
    polygons={key:box(v['x']/scale,v['y']/scale,(v['x']+v['width'])/scale,
                      (v['y']+v['length'])/scale)
              for key,v in record['geometry'].items() if v['present']}
    floor=box(0,0,record['floor']['width'],record['floor']['length'])
    overlap=[]
    contacts=[]
    ids=list(polygons)
    for i,a in enumerate(ids):
        for b in ids[i+1:]:
            amount=polygons[a].intersection(polygons[b]).area
            if amount>1e-9:
                overlap.append([a,b,amount])
            length=polygons[a].boundary.intersection(polygons[b].boundary).length
            if length>=10-1e-9:
                contacts.append(tuple(sorted((a,b))))
    front={key:directional_exposure(poly,{k:p for k,p in polygons.items() if k!=key},'front').exposed_length
           for key,poly in polygons.items() if rooms[key]['room_type'] in ('bathroom','attached_bathroom')}
    hallway_ids={key for key in rooms if rooms[key]['room_type']=='hallway'}
    living_ids={key for key in rooms if rooms[key]['room_type']=='living_room'}
    bedroom_ids={key for key in rooms if rooms[key]['room_type']=='bedroom'}
    hall_area=sum(polygons[key].area for key in hallway_ids)
    living_area=sum(polygons[key].area for key in living_ids)
    bed_areas=[polygons[key].area for key in bedroom_ids]
    area=sum(poly.area for poly in polygons.values())
    minx=min(p.bounds[0] for p in polygons.values());maxx=max(p.bounds[2] for p in polygons.values())
    miny=min(p.bounds[1] for p in polygons.values());maxy=max(p.bounds[3] for p in polygons.values())
    bbox=(maxx-minx)*(maxy-miny)
    halls_for_bed={key:any(key in pair and bool(set(pair)&hallway_ids) for pair in contacts) for key in bedroom_ids}
    return {'overlap_failures':overlap,'outside_floor':[key for key,p in polygons.items() if not floor.covers(p)],
            'floor_coverage_ratio':area/floor.area,'envelope_unused_ratio':1-area/bbox,
            'active_hallways':len(hallway_ids),'hallway_area':hall_area,
            'hallway_to_living_area_ratio':hall_area/living_area if living_area else None,
            'bedroom_area_spread_ratio':max(bed_areas)/min(bed_areas)-1 if bed_areas else None,
            'bathroom_front_visible_lengths':front,
            'bathrooms_with_any_front_visibility':sum(length>1e-9 for length in front.values()),
            'bedrooms_with_10_unit_hall_contact':sum(halls_for_bed.values()),
            'contact_signature':hashlib.sha256(json.dumps(sorted(contacts)).encode()).hexdigest(),
            'contact_pairs_at_least_10_units':[list(pair)for pair in sorted(contacts)]}


def main():
    records={}
    source_hashes={}
    for path in sorted((HERE/'runs').glob('*/result.json')):
        raw=path.read_bytes()
        record=json.loads(raw)
        if record['arguments'].get('pin_result'):
            continue
        records[path.parent.name]=record
        source_hashes[str(path.relative_to(HERE))]=hashlib.sha256(raw).hexdigest()
    controls={}
    for name,record in records.items():
        if record['arguments']['variant']=='baseline':
            key=case_key(record)
            if key not in controls or name.startswith('repeat_'):
                controls[key]=name
    measured={name:geometry_metrics(r)for name,r in records.items()}
    comparisons=[]
    for name,record in records.items():
        if record['arguments']['variant']=='baseline':
            continue
        key=case_key(record)
        baseline_name=controls.get(key)
        if baseline_name is None:
            continue
        baseline=records[baseline_name]
        assert record['snapshot_sha256']==baseline['snapshot_sha256']
        assert record['specification_sha256']==baseline['specification_sha256']
        assert record['effective_profile']==baseline['effective_profile']
        target=baseline.get('objective')
        incumbent=next((i for i in record['incumbents'] if target is not None and i['objective']<=target+1e-9),None)
        weights={item['key']:round(item['weight']*10)/1000 for item in record['effective_profile']['soft_constraints']}
        components={}
        if baseline.get('solved') and record.get('solved'):
            a=baseline['penalty_components_raw'];b=record['penalty_components_raw']
            for component in a.keys()|b.keys():
                factor=weights.get(component,0)
                components[component]={'baseline_raw':a.get(component,0),'candidate_raw':b.get(component,0),
                    'baseline_weighted':a.get(component,0)*factor,
                    'candidate_weighted':b.get(component,0)*factor,
                    'weighted_delta':(b.get(component,0)-a.get(component,0))*factor}
            assert abs(sum(v['weighted_delta']for v in components.values())-(record['objective']-target))<1e-6
        comparisons.append({'id':name,'baseline':baseline_name,'variant':record['arguments']['variant'],
            'stage':'refinement' if record['arguments'].get('refine_from') else 'initial',
            'status':record['status'],'baseline_objective':target,'candidate_objective':record.get('objective'),
            'first_feasible_seconds':record.get('first_feasible_seconds'),
            'first_at_baseline_final_objective_seconds':incumbent['seconds']if incumbent else None,
            'baseline_first_at_final_objective_seconds':next((i['seconds']for i in baseline['incumbents'] if i['objective']<=target+1e-9),None) if target is not None else None,
            'components':components,'worse_weighted_components':[k for k,v in components.items() if v['weighted_delta']>1e-9],
            'geometry_metrics':measured[name],'baseline_geometry_metrics':measured[baseline_name]})
    output={'scope':'Initial and matched one-pass refinement layouts, paired separately by starting plan/profile; completed result files at analysis time; no solves, post-processing or openings.',
            'record_count':len(records),'source_result_sha256':source_hashes,
            'controls':list(controls.values()),'geometry_checks':measured,'comparisons':comparisons}
    (HERE/'quality_component_analysis.json').write_text(json.dumps(output,indent=2))
    print('records',len(records),'comparisons',len(comparisons))
    for row in comparisons:
        print(row['id'],'objective',row['baseline_objective'],'->',row['candidate_objective'],
              'target_s',row['first_at_baseline_final_objective_seconds'],'worse',row['worse_weighted_components'],
              'front_bathrooms',row['geometry_metrics']['bathrooms_with_any_front_visibility'] if row['geometry_metrics'] else None)

if __name__=='__main__':
    main()
