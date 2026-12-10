"""Score-ranked selection of retained and historical passing candidates."""


def ranked_candidates(data, mode, legacy_passing=()):
    if mode=="passing_all":
        rows=data.get("passing_candidates",legacy_passing)
    else:
        rows=data.get("elites",[])
        if mode=="passing_archive":
            rows=[r for r in rows if r["passed"]]
    return sorted(rows,key=lambda r:(-r["score"],r["evaluation_id"]))
