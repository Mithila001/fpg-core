"""Rectangle-only, trial-local scoring. No Core routing or solver calls."""
from collections import deque
from heapq import heappop, heappush
from math import hypot

from .geometry import HALLWAY

TRANSIT = {HALLWAY, "living_room", "dining_room", "kitchen"}


def clamp(x):
    return max(0., min(1., x))


def mean(values, default=1.):
    values = list(values)
    return sum(values)/len(values) if values else default


def weighted(scores, weights):
    total = sum(weights[k] for k in scores)
    if total <= 0:
        raise ValueError("Evaluation category has no positive weights")
    return sum(clamp(v)*weights[k] for k, v in scores.items())/total


def distance(a, b):
    return hypot(a[0]-b[0], a[1]-b[1])


def box_gap(a, b):
    return hypot(max(0, a.x-b.right, b.x-a.right), max(0, a.y-b.back, b.y-a.back))


def shared_wall(a, b):
    """Return (shared length, crossing midpoint), excluding corner contacts."""
    if a.right == b.x or b.right == a.x:
        lo, hi = max(a.y, b.y), min(a.back, b.back)
        return (hi-lo, (a.right if a.right == b.x else b.right, (lo+hi)/2)) if hi > lo else None
    if a.back == b.y or b.back == a.y:
        lo, hi = max(a.x, b.x), min(a.right, b.right)
        return (hi-lo, ((lo+hi)/2, a.back if a.back == b.y else b.back)) if hi > lo else None
    return None


def boundary_score(rectangles, width, length):
    area = sum(r.area for r in rectangles)
    inside = sum(max(0, min(width, r.right)-max(0, r.x)) *
                 max(0, min(length, r.back)-max(0, r.y)) for r in rectangles)
    return inside/area, inside == area


def clear_fraction(r, rectangles, direction):
    """Unobstructed side fraction: union of projections of all blockers."""
    spans = []
    for b in rectangles:
        if r.room_id == b.room_id:
            continue
        if direction == "front" and b.back <= r.y or direction == "back" and b.y >= r.back:
            lo, hi = max(r.x,b.x), min(r.right,b.right)
            if lo < hi:
                spans.append((lo,hi))
    covered, end = 0, r.x
    for lo, hi in sorted(spans):
        covered += max(0, hi-max(lo,end))
        end = max(end,hi)
    return clamp(1-covered/r.width)


def exterior_score(rectangles, rules):
    details = []
    for rule in rules:
        rs = [r for r in rectangles if r.room_type in rule["room_types"]]
        if not rs:
            continue
        fractions = {r.room_id:clear_fraction(r,rectangles,rule["direction"]) for r in rs}
        required = rule["required_clear_room_count"]
        best = sorted(fractions.values(), reverse=True)[:required]
        score = sum(best)/required
        passed = len(best) == required and all(v == 1 for v in best)
        details.append({"types":rule["room_types"],"direction":rule["direction"],
                        "score":score,"passed":passed,"clearance":fractions})
    return mean(d["score"] for d in details), all(d["passed"] for d in details), details


def zone_score(rectangles, width, length, settings):
    n = settings["zone_count_per_axis"]
    scores = []
    for r in rectangles:
        zones = settings["valid_zones"].get(r.room_type)
        if not zones:
            continue
        x, y = r.center[0]/width, r.center[1]/length
        d = min(hypot(max((i-1)/n-x, 0, x-i/n), max((j-1)/n-y,0,y-j/n))
                for i,j in zones)
        scores.append(clamp(1-d*settings["falloff_multiplier"]))
    return mean(scores)


def group_score(rectangles, groups, *, diagnostics=None):
    """Compactness via a rectangle-gap MST, purity via intruding rectangle area."""
    scores = []
    for group in groups:
        members = [r for r in rectangles if r.room_type in group["room_types"]]
        if len(members) < 2:
            continue
        remaining = list(members[1:])
        connected = [members[0]]
        edges = []
        while remaining:
            d,i = min((box_gap(a,b),i) for a in connected for i,b in enumerate(remaining))
            connected.append(remaining.pop(i))
            edges.append(d)
        compact = mean(clamp((30-d)/25) for d in edges)
        x,y = min(r.x for r in members),min(r.y for r in members)
        right,back = max(r.right for r in members),max(r.back for r in members)
        allowed = set(group["room_types"])|set(group.get("acceptable_room_types",[]))
        intruding = sum(max(0,min(right,r.right)-max(x,r.x)) *
                        max(0,min(back,r.back)-max(y,r.y))
                        for r in rectangles if r.room_type not in allowed)
        purity = clamp(1-intruding/max(1,(right-x)*(back-y)))
        scores.append((compact+purity)/2)
        if diagnostics is not None:
            diagnostics.append({"name":group["name"],"members":[r.room_id for r in members],
                "bounds":[x,y,right,back],"gaps":edges,"compactness":compact,
                "purity":purity,"intruding_area":intruding,"score":scores[-1]})
    return mean(scores)


def spatial_score(rectangles, width, length, weights, *, diagnostics=None):
    # Coordinate compression and exterior flood-fill distinguish enclosed
    # voids from open concavities. No raster resolution dependency.
    xs = sorted({v for r in rectangles for v in (r.x,r.right)})
    ys = sorted({v for r in rectangles for v in (r.y,r.back)})
    nx,ny = len(xs)-1,len(ys)-1
    occupied = set()
    xi,yi = {v:i for i,v in enumerate(xs)},{v:i for i,v in enumerate(ys)}
    for r in rectangles:
        occupied.update((i,j) for i in range(xi[r.x],xi[r.right])
                        for j in range(yi[r.y],yi[r.back]))
    outside = set((i,j) for i in range(nx) for j in range(ny)
                  if (i in (0,nx-1) or j in (0,ny-1)) and (i,j) not in occupied)
    todo = deque(outside)
    while todo:
        i,j = todo.popleft()
        for a,b in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
            if 0<=a<nx and 0<=b<ny and (a,b) not in occupied and (a,b) not in outside:
                outside.add((a,b))
                todo.append((a,b))
    dead = sum((xs[i+1]-xs[i])*(ys[j+1]-ys[j]) for i in range(nx) for j in range(ny)
               if (i,j) not in occupied and (i,j) not in outside)
    area = sum(r.area for r in rectangles)
    envelope = (xs[-1]-xs[0])*(ys[-1]-ys[0])
    detail = {"compactness":area/envelope,"dead_space":1-dead/envelope,
              "coverage":clamp(area/(width*length))}
    if diagnostics is not None:
        diagnostics.update(envelope=[xs[0],ys[0],xs[-1],ys[-1]],
            occupied_area=area,envelope_area=envelope,
            gaps=[[xs[i],ys[j],xs[i+1],ys[j+1]] for i in range(nx) for j in range(ny)
                  if (i,j) not in occupied and (i,j) not in outside])
    return weighted(detail,weights), {**detail,"enclosed_gap_area":dead}


class Circulation:
    """Crossing-midpoint graph; Dijkstra states identify the room and entry portal."""
    def __init__(self, rectangles, relations, settings):
        self.rooms = {r.room_id:r for r in rectangles}
        self.settings = settings
        self.edges = {r.room_id:{} for r in rectangles}
        self.contacts = []
        for i,a in enumerate(rectangles):
            for b in rectangles[i+1:]:
                contact = shared_wall(a,b)
                if contact and contact[0] >= settings["minimum_shared_wall"]:
                    length, point = contact
                    self.edges[a.room_id][b.room_id] = point
                    self.edges[b.room_id][a.room_id] = point
                    self.contacts.append({"rooms":[a.room_id,b.room_id],"length":length,"point":point})
        self.attached = {}
        for rel in relations:
            a = self.rooms.get(str(rel.source_room_id))
            if a is None:
                continue
            for tid in rel.target_room_ids:
                b = self.rooms.get(str(tid))
                if b is None:
                    continue
                if a.room_type == "attached_bathroom" and b.room_type == "bedroom":
                    self.attached.setdefault(a.room_id,set()).add(b.room_id)
                elif b.room_type == "attached_bathroom" and a.room_type == "bedroom":
                    self.attached.setdefault(b.room_id,set()).add(a.room_id)
        self.cache = {}

    def route(self, source, target):
        key = source,target
        if key in self.cache:
            return self.cache[key]
        allowed = TRANSIT
        exception = self.attached.get(source,set())|self.attached.get(target,set())
        start = source,""
        goal = "",""
        queue = [(0.,start)]
        costs = {start:0.}
        parent = {}
        while queue:
            cost,state = heappop(queue)
            if cost != costs.get(state):
                continue
            if state == goal:
                states = []
                while state != start:
                    states.append(state)
                    state = parent[state]
                states.reverse()
                steps = [s for s in states if s != goal]
                points = [self.rooms[source].center]
                points.extend(self.edges[room][prev] for room,prev in steps)
                points.append(self.rooms[target].center)
                intermediate = [room for room,_ in steps if room != target]
                length = sum(distance(a,b) for a,b in zip(points,points[1:]))
                result = {"source":source,"target":target,"reachable":True,
                          "points":points,"rooms":[source,*intermediate,target],
                          "distance":length,"cost":cost,"intermediate":intermediate}
                self.cache[key] = result
                return result
            room,prev = state
            p = self.edges[room][prev] if prev else self.rooms[room].center
            if room == target:
                neighbors = [(goal,distance(p,self.rooms[target].center))]
            else:
                neighbors = []
                for nxt,cross in self.edges[room].items():
                    if nxt == prev or nxt == source:
                        continue
                    kind = self.rooms[nxt].room_type
                    # An attached bath may be entered/exited only via its prepared
                    # associated bedroom, when a pairing exists.
                    if nxt in self.attached and room not in self.attached[nxt]:
                        continue
                    if room in self.attached and nxt not in self.attached[room]:
                        continue
                    if nxt != target and kind not in allowed and nxt not in exception:
                        continue
                    penalty = 0
                    if nxt != target and kind != HALLWAY and nxt not in exception:
                        penalty = self.settings["kitchen_crossing_penalty"] if kind == "kitchen" else self.settings["public_crossing_penalty"]
                    neighbors.append(((nxt,room),distance(p,cross)+penalty))
            for nxt,delta in neighbors:
                new = cost+delta
                if new < costs.get(nxt,float("inf")):
                    costs[nxt] = new
                    parent[nxt] = state
                    heappush(queue,(new,nxt))
        result = {"source":source,"target":target,"reachable":False,"points":[],"rooms":[],
                  "distance":None,"cost":None,"intermediate":[]}
        self.cache[key] = result
        return result


def circulation_score(rectangles, relations, settings, preferences, floor_area):
    graph = Circulation(rectangles,relations,settings)
    rooms = graph.rooms
    def preferred_pair(source,targets):
        choices = [graph.route(source,t) for t in targets if t != source]
        if choices:
            return min(choices,key=lambda r:(not r["reachable"],r["cost"] if r["reachable"] else 0,r["target"]))
        return None
    requests = {}
    def add(route, label):
        if route is not None:
            key = route["source"],route["target"]
            requests.setdefault(key,{**route,"labels":[]})["labels"].append(label)
    anchors = [r.room_id for r in rectangles if r.room_type == "veranda"] or [
        r.room_id for r in rectangles if r.room_type == "living_room"]
    # Entrance reachability checks every regular room, including private endpoints.
    if anchors:
        for r in rectangles:
            if r.room_type != HALLWAY and r.room_id not in anchors:
                add(preferred_pair(r.room_id,anchors),"entrance access")
    relation_scores = []
    for rel in relations:
        source = str(rel.source_room_id)
        if source not in rooms:
            continue
        targets = [str(t) for t in rel.target_room_ids if str(t) in rooms and str(t)!=source]
        if not targets:
            continue
        adjacent = [t in graph.edges[source] for t in targets]
        all_required = rel.match_policy.value == "and"
        strength = 2 if rel.strength.value == "hard" else 1
        relation_scores.extend([mean(adjacent) if all_required else float(any(adjacent))]*strength)
        if all_required:
            for t in targets:
                add(graph.route(source,t),"prepared relationship")
        else:
            add(preferred_pair(source,targets),"prepared relationship")
    for pair,preference in preferences.items():
        a,b = pair.split(":")
        for r in rectangles:
            if r.room_type == a:
                targets = [s.room_id for s in rectangles if s.room_type == b]
                if a == "attached_bathroom" and r.room_id in graph.attached:
                    targets = [t for t in targets if t in graph.attached[r.room_id]]
                route = preferred_pair(r.room_id,targets)
                add(route,"travel preference")
                if route and route["reachable"]:
                    record = requests[route["source"],route["target"]]
                    lo,hi = preference["preferred_distance"],preference["zero_score_distance"]
                    gap = box_gap(rooms[route["source"]],rooms[route["target"]])
                    record["proximity_score"] = clamp((hi-gap)/(hi-lo))
    routes = list(requests.values())
    reachable = [r for r in routes if r["reachable"]]
    used = {rid for r in reachable for rid in r["intermediate"] if rooms[rid].room_type==HALLWAY}
    distance_scores, crossings, suitability = [],[],[]
    for r in reachable:
        direct = distance(rooms[r["source"]].center,rooms[r["target"]].center)
        efficiency = clamp(direct/max(r["distance"],1e-9))
        distance_scores.append((efficiency+r.get("proximity_score",efficiency))/2)
        intermediate = [rooms[i].room_type for i in r["intermediate"]]
        crossings.append(1/(1+sum(t!=HALLWAY for t in intermediate)))
        suitability.append(mean(1 if t==HALLWAY else .8 if t in ("living_room","dining_room")
                                else .35 if t=="kitchen" else .8 for t in intermediate))
    halls = [r for r in rectangles if r.room_type==HALLWAY]
    hall_details = []
    for h in halls:
        # Degree is only a proxy for useful alternative connections; never
        # remove a hallway just because the chosen shortest routes do not use it.
        degree = len(graph.edges[h.room_id])
        hall_details.append({"room_id":h.room_id,"neighbors":degree,
                             "used":h.room_id in used,
                             "contribution":(float(h.room_id in used)+min(1.,degree/2))/2})
    hall_area = sum(r.area for r in halls)/floor_area
    target = settings["hallway_area_target"]
    hall_eff = mean(d["contribution"] for d in hall_details) * clamp(target/max(target,hall_area))
    detail = {"reachability":len(reachable)/len(routes) if routes else 1.,
              "distance":mean(distance_scores,0. if routes else 1.),
              "crossings":mean(crossings,0. if routes else 1.),
              "suitability":mean(suitability,0. if routes else 1.),
              "hallway_efficiency":hall_eff}
    return weighted(detail,settings["weights"]), mean(relation_scores), {
        "components":detail,"routes":routes,"contacts":graph.contacts,"hallways":hall_details,
        "hallway_area_fraction":hall_area}


def evaluate(rectangles, specification, config):
    width,length = specification.floor.width,specification.floor.length
    boundary,inside = boundary_score(rectangles,width,length)
    exterior,clear,exterior_details = exterior_score(rectangles,config["exterior_rules"])
    critical = {"boundary":boundary,"exterior":exterior}
    passed = inside and clear
    c = 50*weighted(critical,config["critical_weights"])
    if not passed:
        return {"score":min(c,49.999999),"critical_score":min(c,49.999999),
                "functional_score":None,"passed":False,"critical":critical,
                "exterior":exterior_details,"functional":None,"circulation":None,"spatial":None}
    circulation,relationships,circulation_details = circulation_score(
        rectangles,specification.room_relations,config["circulation"],
        config["proximity_preferences"],width*length)
    spatial,spatial_details = spatial_score(rectangles,width,length,config["spatial"]["weights"])
    functional = {"circulation":circulation,"zone":zone_score(rectangles,width,length,config["zones"]),
                  "group_purity":group_score(rectangles,config["groups"]),
                  "spatial_distribution":spatial,"relationships":relationships}
    f = 50*weighted(functional,config["functional_weights"])
    return {"score":50+f,"critical_score":50.,"functional_score":f,"passed":True,
            "critical":critical,"exterior":exterior_details,"functional":functional,
            "circulation":circulation_details,"spatial":spatial_details}
