"""Explain the recorded Sequence Pair without changing search or scores."""
from .geometry import decode_sequences


def inspect_sequence(record, parent=None):
    if not record:
        return None
    first,second=record["first"],record["second"]
    rs={r["room_id"]:r for r in record["rectangles"]}
    sizes={rid:(r["width"],r["length"]) for rid,r in rs.items()}
    base=decode_sequences(tuple(first),tuple(second),sizes)
    ox=rs[first[0]]["x"]-base[first[0]][0]
    oy=rs[first[0]]["y"]-base[first[0]][1]
    rank1={r:i for i,r in enumerate(first)}
    rank2={r:i for i,r in enumerate(second)}
    before={r["room_id"]:r for r in (parent or {}).get("rectangles",[])}
    rows=[]
    relations=[]
    for i,a in enumerate(first):
        r=rs[a]
        x,y=base[a]
        previous=before.get(a)
        horizontal=[b for b in first[:i] if rank2[b]<rank2[a]]
        vertical=[b for b in first[:i] if rank2[b]>rank2[a]]
        rows.append({"id":a,"type":r["room_type"],"rank1":i+1,"rank2":rank2[a]+1,
                     "width":r["width"],"length":r["length"],"area":r["width"]*r["length"],
                     "x":r["x"],"y":r["y"],"base_x":x,"base_y":y,
                     "x_sources":[b for b in horizontal if base[b][0]+sizes[b][0]==x],
                     "y_sources":[b for b in vertical if base[b][1]+sizes[b][1]==y],
                     "x_predecessors":horizontal,"y_predecessors":vertical,
                     "size_change":previous is not None and
                         (previous["width"],previous["length"])!=sizes[a],
                     "position_change":previous is not None and
                         (previous["x"],previous["y"])!=(r["x"],r["y"]),
                     "added":parent is not None and previous is None})
        for b in first[i+1:]:
            relations.append({"a":a,"b":b,"axis":"X" if rank2[a]<rank2[b] else "Y"})
    span_x=max(x+sizes[a][0] for a,(x,y) in base.items())
    span_y=max(y+sizes[a][1] for a,(x,y) in base.items())
    genome=record.get("genome") or []
    return {"first":first,"second":second,"rows":rows,"relations":relations,
            "offset":[ox,oy],"offset_genes":genome[-2:] if len(genome)>=3 else None,
            "hallway_count":sum(r["room_type"]=="hallway" for r in rs.values()),
            "span":[span_x,span_y],"parent_id":record.get("parent_id"),
            "mutation":record["mutation"],
            "added":[r for r in rs if r not in before] if parent else [],
            "removed":[r for r in before if r not in rs] if parent else [],
            "first_changed":parent is not None and first!=parent["first"],
            "second_changed":parent is not None and second!=parent["second"]}


def pair_relation(info,a,b):
    if not info or not a or not b or a==b:
        return None
    first,second=info["first"],info["second"]
    if a not in first or b not in first:
        return None
    forward=first.index(a)<first.index(b)
    same=forward==(second.index(a)<second.index(b))
    left,right=(a,b) if forward else (b,a)
    return {"axis":"X" if same else "Y","same_order":same,"before":left,"after":right,
            "description":f"{left} is {'left of' if same else 'below'} {right}"}
