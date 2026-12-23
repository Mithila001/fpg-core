"""Read-only evaluator inspection using the recorded score and exact trial formulas.

Detailed geometry is reconstructed on demand; saved scores are never changed.
"""
import json

from .geometry import Rectangle
from .scoring import boundary_score, zone_score, group_score, spatial_score, clamp, distance, mean

METHODS = {
    "boundary": "Floor boundary compliance",
    "exterior": "Exterior clearance",
    "circulation": "Circulation quality",
    "zone": "Zone suitability",
    "group_purity": "Functional group purity",
    "spatial_distribution": "Spatial distribution",
    "relationships": "Direct room relationships",
}
CRITICAL = {"boundary","exterior"}
ROUTE_FILTERS = {"entrance access":"Entrance access","all":"All evaluated routes",
                 "prepared relationship":"Prepared relationships","travel preference":"Travel preferences",
                 "unreachable":"Unreachable routes"}
GREEN = "#4ec9b0"
RED = "#f08075"
AMBER = "#ffca66"
BLUE = "#75beff"


def percent(v):
    return f"{100*v:.1f}%"


def pretty(s):
    return s.replace("_"," ").title()


def box(bounds, color=BLUE, *, fill=.15, dash=False):
    return {"bounds":bounds,"color":color,"fill":fill,"dash":dash}


def line(points, color=GREEN, *, dash=False, width=2.5, alpha=.9):
    return {"points":points,"color":color,"dash":dash,"width":width,"alpha":alpha}


def item(key, name, value, detail, *, boxes=(), lines=(), markers=(), room=None, other=None):
    return {"key":key,"name":name,"value":value,"detail":detail,
            "boxes":list(boxes),"lines":list(lines),"markers":list(markers),
            "room":room,"other":other}


def overlays(items):
    return {key:[v for i in items for v in i[key]] for key in ("boxes","lines","markers")}


def _clear_segments(room, rectangles, direction):
    spans=[]
    for b in rectangles:
        if room.room_id==b.room_id:
            continue
        if (direction=="front" and b.back<=room.y) or (direction=="back" and b.y>=room.back):
            lo,hi=max(room.x,b.x),min(room.right,b.right)
            if lo<hi:
                spans.append((lo,hi))
    merged=[]
    for lo,hi in sorted(spans):
        if merged and lo<=merged[-1][1]:
            merged[-1][1]=max(merged[-1][1],hi)
        else:
            merged.append([lo,hi])
    y=room.y if direction=="front" else room.back
    lines=[]
    cursor=room.x
    for lo,hi in merged:
        if cursor<lo:
            lines.append(line([(cursor,y),(lo,y)],width=5))
        lines.append(line([(lo,y),(hi,y)],RED,width=5))
        cursor=hi
    if cursor<room.right:
        lines.append(line([(cursor,y),(room.right,y)],width=5))
    return lines


def circulation_items(circ, rooms, route_filter):
    routes=circ["routes"]
    items=[]
    for r in routes:
        if route_filter=="unreachable" and r["reachable"]:
            continue
        if route_filter not in ("all","unreachable") and route_filter not in r["labels"]:
            continue
        a,b=rooms[r["source"]],rooms[r["target"]]
        labels=", ".join(dict.fromkeys(r["labels"]))
        if r["reachable"]:
            direct=distance(a.center,b.center)
            eff=clamp(direct/max(r["distance"],1e-9))
            prox=r.get("proximity_score")
            distance_score=(eff+r.get("proximity_score",eff))/2
            types=[rooms[i].room_type for i in r["intermediate"]]
            crossings=1/(1+sum(t!="hallway" for t in types))
            suitability=mean(1 if t=="hallway" else .8 if t in ("living_room","dining_room")
                             else .35 if t=="kitchen" else .8 for t in types)
            detail=(f'{labels}\nPath: {" → ".join(r["rooms"])}\n'
                    f'Distance: {r["distance"]:.2f} u · weighted cost: {r["cost"]:.2f}\n'
                    f'Direct distance: {direct:.2f} u · route efficiency: {percent(eff)}\n'
                    f'Proximity: {percent(prox) if prox is not None else "not applied"} · distance score: {percent(distance_score)}\n'
                    f'Crossings score: {percent(crossings)} · suitability: {percent(suitability)}')
            paths=[line(r["points"],GREEN)]
            value=f'{r["distance"]:.1f} u'
            marks=[{"point":a.center,"color":GREEN},{"point":b.center,"color":GREEN}]
        else:
            detail=f"{labels}\nNo permitted route. Counts against reachability; excluded from reachable-route averages."
            # Straight dotted line is a diagnostic link, not a traversable route.
            paths=[line([a.center,b.center],RED,dash=True,width=1.6,alpha=.7)]
            marks=[{"point":a.center,"color":RED,"cross":True},{"point":b.center,"color":RED,"cross":True}]
            value="Unreachable"
        items.append(item(json.dumps([r["source"],r["target"]]),f'{r["source"]} → {r["target"]}',value,detail,
                          lines=paths,markers=marks,room=a.room_id,other=b.room_id))
    return items


def prepared_relations(data):
    """New manifests hold actual prepared relations; legacy runs can be reconstructed."""
    if "room_relations" in data:
        return data["room_relations"],"Recorded prepared relationships"
    from fpg_lab.foundation.core_integration.adapter import FpgCoreAdapter
    from fpg_lab.foundation.core_integration.config_codec import CoreConfigCodec
    from fpg_lab.foundation.serialization import to_jsonable
    core=CoreConfigCodec().validate_for_flow(data["configuration"]["preprocessing_profile"],"t02a")
    prepared=FpgCoreAdapter(core.config).preprocess(data["request"],debug=False).result
    return to_jsonable(prepared.generation_spec.room_relations),"Reconstructed from saved input using current Core; original aggregate score is recorded"


def evaluate_view(data, record, method, route_filter="entrance access", relations=None):
    if not record:
        return None
    s=record["scores"]
    config=data["configuration"]
    category="critical" if method in CRITICAL else "functional"
    values=s.get(category)
    weights=config[category+"_weights"]
    max_points=50*weights[method]/sum(weights.values())
    result={"title":METHODS[method],"category":category,"maximum":max_points,
            "score":None if values is None else values[method],"items":[],"components":[],
            "note":"","extra":[]}
    if values is None:
        result["note"]="Skipped: not all critical checks passed. No functional results were recorded."
        return result
    rects=tuple(Rectangle(**r) for r in record["rectangles"])
    rooms={r.room_id:r for r in rects}
    fw,fh=data["floor"]["width"],data["floor"]["length"]
    items=result["items"]
    if method=="boundary":
        result["note"]="Occupied rectangle area inside the prepared floor divided by total rectangle area. Full compliance is required."
        for r in rects:
            v,_=boundary_score((r,),fw,fh)
            items.append(item(r.room_id,r.room_id,percent(v),f'Area: {r.area:g} u² · outside: {r.area*(1-v):.1f} u²',
                room=r.room_id,boxes=[box([r.x,r.y,r.right,r.back],GREEN if v==1 else RED,fill=0)]))
    elif method=="exterior":
        result["note"]="Green side segments have no blocker in the required direction; red segments are obstructed. Best required room(s) per rule determine its score."
        for i,d in enumerate(s["exterior"]):
            result["components"].append(("/".join(d["types"])+" · "+d["direction"],d["score"],None))
            for rid,v in d["clearance"].items():
                r=rooms[rid]
                items.append(item(f"{i}:{rid}",rid+" · "+d["direction"],percent(v),
                    f'Rule {"passed" if d["passed"] else "failed"} · clear width: {v*r.width:.2f}/{r.width} u',
                    lines=_clear_segments(r,rects,d["direction"]),room=rid))
    elif method=="circulation":
        circ=s["circulation"]
        result["note"]="Green: evaluated reachable routes. Dashed red: unreachable endpoint pairs, not travel paths. Amber: potential shared-wall crossing."
        result["components"]=[(pretty(k),v,config["circulation"]["weights"][k]) for k,v in circ["components"].items()]
        items.extend(circulation_items(circ,rooms,route_filter))
        routes=circ["routes"]
        entrances=[r for r in routes if "entrance access" in r["labels"]]
        result["extra"].append(f'All requests: {sum(r["reachable"] for r in routes)}/{len(routes)} reachable · Entrance: {sum(r["reachable"] for r in entrances)}/{len(entrances)} reachable')
        result["extra"].append(f'Potential crossings: {len(circ["contacts"])} · minimum shared wall: {config["circulation"]["minimum_shared_wall"]} u')
        result["extra"].append(f'Hallway area: {percent(circ["hallway_area_fraction"])} of floor')
        for h in circ["hallways"]:
            result["extra"].append(f'{h["room_id"]}: {h["neighbors"]} connections · {"used" if h["used"] else "unused"} · contribution {percent(h["contribution"])}')
    elif method=="zone":
        result["note"]="Green cells are the configured preferred zones for the selected room. Score decreases with normalized center distance outside those zones."
        n=config["zones"]["zone_count_per_axis"]
        for r in rects:
            zones=config["zones"]["valid_zones"].get(r.room_type)
            if not zones:
                continue
            v=zone_score((r,),fw,fh,config["zones"])
            boxes=[box([(i-1)*fw/n,(j-1)*fh/n,i*fw/n,j*fh/n],GREEN) for i,j in zones]
            items.append(item(r.room_id,r.room_id,percent(v),
                f'Center: ({r.center[0]:.1f}, {r.center[1]:.1f}) u · {len(zones)} preferred zones',
                boxes=boxes,markers=[{"point":r.center,"color":AMBER}],room=r.room_id))
    elif method=="group_purity":
        result["note"]="Group envelope and intrusion area; compactness uses minimum spanning-tree distances between rectangle boundaries."
        groups=[]
        group_score(rects,config["groups"],diagnostics=groups)
        for g in groups:
            items.append(item(g["name"],pretty(g["name"]),percent(g["score"]),
                f'Compactness: {percent(g["compactness"])} · purity: {percent(g["purity"])}\nMembers: {", ".join(g["members"])}\nIntruding area: {g["intruding_area"]:g} u² · tree gaps: {", ".join(f"{v:.1f}" for v in g["gaps"])} u',
                boxes=[box(g["bounds"],BLUE,fill=.07,dash=True)]))
    elif method=="spatial_distribution":
        result["note"]="Envelope is the bounding rectangle of all rooms. Red cells mark enclosed empty space (not open exterior concavities)."
        geometry={}
        spatial_score(rects,fw,fh,config["spatial"]["weights"],diagnostics=geometry)
        detail=s["spatial"]
        result["components"]=[(pretty(k),detail[k],w) for k,w in config["spatial"]["weights"].items()]
        result["extra"]=[f'Occupied area: {geometry["occupied_area"]:g} u²',
            f'Envelope area: {geometry["envelope_area"]:g} u²',
            f'Enclosed gap area: {detail["enclosed_gap_area"]:g} u²',
            f'Floor area: {fw*fh:g} u²']
        items.append(item("envelope","Layout envelope",percent(detail["compactness"]),
            "Occupied area / bounding rectangle area.",boxes=[box(geometry["envelope"],BLUE,fill=0,dash=True)]))
        items.append(item("gaps","Enclosed empty cells",percent(detail["dead_space"]),
            f'{len(geometry["gaps"])} compressed cells · {detail["enclosed_gap_area"]:g} u²',
            boxes=[box(v,RED) for v in geometry["gaps"]]))
    elif method=="relationships":
        result["note"]="Direct shared-wall adjacency, not path reachability. AND requires all active targets; OR requires any. Hard relationships receive double weight but remain functional."
        if relations is None:
            result["extra"].append("Prepared relation details are unavailable. The aggregate score above is recorded.")
            return result
        records,source=relations
        result["extra"].append(source)
        contacts={frozenset(c["rooms"]):c for c in s["circulation"]["contacts"]}
        for i,rel in enumerate(records):
            a=rel["source_room_id"]
            if a not in rooms:
                continue
            targets=[t for t in rel["target_room_ids"] if t in rooms and t!=a]
            if not targets:
                continue
            matched=[t for t in targets if frozenset((a,t)) in contacts]
            v=len(matched)/len(targets) if rel["match_policy"]=="and" else float(bool(matched))
            items.append(item(str(i),a+" · "+rel["match_policy"].upper(),percent(v),
                f'{rel["strength"]} · matched: {", ".join(matched) or "none"}\nTargets: {", ".join(targets)}',
                lines=[line([rooms[a].center,rooms[t].center],GREEN if t in matched else RED,dash=t not in matched)
                       for t in targets],room=a))
    return result
