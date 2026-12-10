"""Trial-local Sequence Pair genome, integer decoder and center-point export."""
from dataclasses import dataclass
from math import ceil, floor, hypot, isfinite
from random import Random

HALLWAY = "hallway"
PUBLIC = {"living_room", "dining_room", "kitchen"}
PRIVATE = {"bedroom", "attached_bathroom"}


@dataclass(frozen=True, slots=True)
class Rectangle:
    room_id: str
    room_type: str
    x: int
    y: int
    width: int
    length: int

    @property
    def right(self):
        return self.x + self.width

    @property
    def back(self):
        return self.y + self.length

    @property
    def center(self):
        return self.x + self.width / 2, self.y + self.length / 2

    @property
    def area(self):
        return self.width * self.length


def _valid_sizes(room, floor_width, floor_length, hallway_width):
    """Width-axis semantics follow the prepared Core room-size contract."""
    size = room.size
    minimum = max(1, ceil(size.min_width))
    maximum = floor(size.max_width)
    is_hall = room.room_type.value == HALLWAY
    axis = size.width_axis.value
    options = []
    for w in range(minimum, floor_width + 1):
        low = max(minimum, ceil(size.min_area / w))
        high = min(floor_length, floor(size.max_area / w))
        for h in range(low, high + 1):
            if axis == "x" and w > maximum or axis == "y" and h > maximum:
                continue
            if axis == "any" and min(w, h) > maximum:
                continue
            if is_hall and min(w, h) != hallway_width:
                continue
            options.append((w, h))
    if not options:
        raise ValueError(f"No integer dimensions satisfy the prepared limits for {room.id}")
    return tuple(options)


@dataclass(frozen=True, slots=True)
class Genome:
    first: tuple[int, ...]
    second: tuple[int, ...]
    size_indexes: tuple[int, ...]
    hallway_count: int
    offset_x: float
    offset_y: float

    def vector(self):
        return (*self.first, *self.second, *self.size_indexes,
                self.hallway_count, self.offset_x, self.offset_y)


def decode_sequences(first, second, sizes):
    """Longest paths in the two precedence DAGs; same order = left,
    opposite order = below. Both DAGs have first as a topological order.
    """
    n = len(first)
    if len(second) != n or len(set(first)) != n or set(first) != set(second):
        raise ValueError("Both sequences must contain the same unique room IDs")
    rank = {i: k for k, i in enumerate(second)}
    x = dict.fromkeys(first, 0)
    y = dict.fromkeys(first, 0)
    for k, i in enumerate(first):
        w, h = sizes[i]
        if w <= 0 or h <= 0:
            raise ValueError("Room dimensions must be positive")
        for j in first[k + 1:]:
            if rank[i] < rank[j]:
                x[j] = max(x[j], x[i] + w)
            else:
                y[j] = max(y[j], y[i] + h)
    return {i: (x[i], y[i]) for i in first}


class Encoding:
    """Fixed-length numeric archive vector; actual permutations, not random keys.

    All reserved hallway IDs exist in the genome. The active prefix is decoded.
    Resizing selects from legal integer dimension pairs, never repairs invalid sizes.
    """
    def __init__(self, prepared, hallway_width=10):
        spec = prepared.generation_spec
        self.rooms = tuple(r for r in spec.rooms if r.room_type.value != HALLWAY)
        self.halls = tuple(r for r in spec.rooms if r.room_type.value == HALLWAY)
        self.slots = self.rooms + self.halls
        self.n = len(self.slots)
        self.width, self.length = floor(spec.floor.width), floor(spec.floor.length)
        self.min_halls = prepared.hallway_room_count_range.minimum
        self.max_halls = prepared.hallway_room_count_range.maximum
        if len(self.halls) != self.max_halls:
            raise ValueError("Prepared hallway slots do not match the maximum")
        self.options = tuple(_valid_sizes(r, self.width, self.length, hallway_width)
                             for r in self.slots)
        self.option_lookup = tuple({pair: i for i, pair in enumerate(opts)}
                                   for opts in self.options)
        self.small = tuple(tuple(sorted(range(len(opts)), key=lambda i: opts[i][0]*opts[i][1])
                                 [:max(1, len(opts)//2)]) for opts in self.options)
        self.solution_dim = 3 * self.n + 3
        self.grid = prepared.candidate_grid
        self.nodes = tuple((float(x), float(y)) for x in self.grid.x_positions[1:-1]
                           for y in self.grid.y_positions[1:-1])
        if len(self.nodes) < len(self.rooms) + self.max_halls:
            raise ValueError("Not enough interior grid nodes for the prepared room slots")

    def initialize(self, rng: Random):
        order = list(range(self.n))
        first = tuple(rng.sample(order, self.n))
        second = tuple(rng.sample(order, self.n))
        indexes = tuple(rng.choice(self.small[i]) if rng.random() < .7
                        else rng.randrange(len(opts)) for i, opts in enumerate(self.options))
        return Genome(first, second, indexes, rng.randint(self.min_halls, self.max_halls),
                      rng.random(), rng.random())

    def unpack(self, vector):
        n = self.n
        if len(vector) != self.solution_dim or not all(isfinite(float(v)) for v in vector):
            raise ValueError("Invalid genome vector")
        a, b, sizes = (tuple(int(v) for v in vector[i*n:(i+1)*n]) for i in range(3))
        if set(a) != set(range(n)) or set(b) != set(range(n)):
            raise ValueError("Invalid permutation")
        if any(not 0 <= j < len(self.options[i]) for i, j in enumerate(sizes)):
            raise ValueError("Invalid room-size index")
        count = int(vector[-3])
        ox, oy = map(float, vector[-2:])
        if not self.min_halls <= count <= self.max_halls or not (0 <= ox <= 1 and 0 <= oy <= 1):
            raise ValueError("Invalid hallway count or offset")
        return Genome(a, b, sizes, count, ox, oy)

    def decode(self, genome):
        active = len(self.rooms) + genome.hallway_count
        first = tuple(i for i in genome.first if i < active)
        second = tuple(i for i in genome.second if i < active)
        sizes = {i: self.options[i][genome.size_indexes[i]] for i in first}
        positions = decode_sequences(first, second, sizes)
        span_x = max(positions[i][0] + sizes[i][0] for i in first)
        span_y = max(positions[i][1] + sizes[i][1] for i in first)
        dx = round(max(0, self.width - span_x) * genome.offset_x)
        dy = round(max(0, self.length - span_y) * genome.offset_y)
        return tuple(Rectangle(str(self.slots[i].id), self.slots[i].room_type.value,
                               positions[i][0] + dx, positions[i][1] + dy, *sizes[i])
                     for i in range(active))

    def mutate(self, genome, rng, settings):
        a, b, indexes = list(genome.first), list(genome.second), list(genome.size_indexes)
        count, ox, oy = genome.hallway_count, genome.offset_x, genome.offset_y
        active = len(self.rooms) + count
        weights = settings["mutation_weights"]
        choices = [k for k, w in weights.items() if w > 0 and (
            k not in ("swap", "move") or active > 1) and (
            k != "resize_room" or bool(self.rooms)) and (
            k not in ("rotate_hallway", "resize_hallway") or count > 0) and (
            k != "hallway_count" or self.min_halls < self.max_halls)]
        op = rng.choices(choices, [weights[k] for k in choices])[0]
        if op in ("swap", "move"):
            seq = rng.choice((a, b))
            p, q = rng.sample([j for j, i in enumerate(seq) if i < active], 2)
            if op == "swap":
                seq[p], seq[q] = seq[q], seq[p]
            else:
                seq.insert(q, seq.pop(p))
        elif op == "hallway_count":
            count = rng.choice([c for c in (count-1, count+1)
                                if self.min_halls <= c <= self.max_halls])
        elif op == "shift":
            if rng.random() < .5:
                ox = min(1., max(0., ox + rng.uniform(-1, 1)*settings["offset_step"]))
            else:
                oy = min(1., max(0., oy + rng.uniform(-1, 1)*settings["offset_step"]))
        else:
            i = (rng.randrange(len(self.rooms)) if op == "resize_room"
                 else rng.randrange(len(self.rooms), active))
            opts = self.options[i]
            w, h = opts[indexes[i]]
            if op == "rotate_hallway":
                indexes[i] = self.option_lookup[i].get((h, w), indexes[i])
            else:
                step = settings["dimension_step"]
                tw, th = w, h
                delta = rng.choice((-1, 1)) * rng.randint(1, step)
                if op == "resize_hallway":
                    if w <= h:
                        th += delta
                    else:
                        tw += delta
                elif rng.random() < .5:
                    tw += delta
                else:
                    th += delta
                if rng.random() < .1 and op == "resize_room":
                    indexes[i] = rng.randrange(len(opts))
                else:
                    indexes[i] = min(range(len(opts)), key=lambda j:
                        (opts[j][0]-tw)**2 + (opts[j][1]-th)**2)
        return Genome(tuple(a), tuple(b), tuple(indexes), count, ox, oy), op

    def snap(self, rectangles, prepared):
        """Snap centers only, in stable room order, to unique interior nodes."""
        from fpg_core.domain import CandidateMap, CandidatePoint, RoomType
        available = set(self.nodes)
        hints, diagnostics = [], []
        for r in rectangles:
            x, y = r.center
            distance_key = lambda p: ((p[0]-x)**2+(p[1]-y)**2, p)
            nearest = min(self.nodes, key=distance_key)
            point = min(available, key=distance_key)
            available.remove(point)
            hints.append(CandidatePoint(room_id=r.room_id, room_type=RoomType(r.room_type),
                                        x=point[0], y=point[1]))
            diagnostics.append({"room_id": r.room_id, "center": [x, y], "x": point[0],
                                "y": point[1], "distance": hypot(point[0]-x, point[1]-y),
                                "collision_repaired": nearest != point})
        result = CandidateMap(grid=self.grid, points=tuple(hints))
        prepared.generation_spec_for_candidate(result)
        return result, diagnostics


def diversity_axes(encoding, bins):
    types = {r.room_type.value for r in encoding.slots}
    relative = bool(types & PUBLIC) and bool(types & PRIVATE)
    axes = []
    for key, label, limits, applicable in (
        ("horizontal", "Private/public X", (-.5, .5), relative),
        ("vertical", "Private/public Y", (-.5, .5), relative),
        ("hallway_count", "Hallway count", (encoding.min_halls-.5, encoding.max_halls+.5), True),
        ("garage_x", "Garage X", (0., 1.), "garage" in types),
        ("veranda_x", "Veranda X", (0., 1.), "veranda" in types),
        ("room_spread", "Room spread", (0., 1.), len(encoding.rooms)>1),
        ("hallway_spread", "Hallway spread", (0., 1.), encoding.max_halls>1),
    ):
        n = encoding.max_halls-encoding.min_halls+1 if key == "hallway_count" else bins
        axes.append({"key":key, "label":label, "range":list(limits), "bins":n if applicable else 1,
                     "applicable":applicable})
    return axes


def measures(rectangles, width, length, axes):
    def center(rs):
        return (sum(r.center[0] for r in rs)/len(rs), sum(r.center[1] for r in rs)/len(rs))
    def spread(rs):
        distances = [hypot(a.center[0]-b.center[0], a.center[1]-b.center[1])
                     for i, a in enumerate(rs) for b in rs[i+1:]]
        return sum(distances)/len(distances)/hypot(width,length) if distances else 0.
    public = [r for r in rectangles if r.room_type in PUBLIC]
    private = [r for r in rectangles if r.room_type in PRIVATE]
    halls = [r for r in rectangles if r.room_type == HALLWAY]
    dx, dy = (0., 0.)
    if public and private:
        p, q = center(public), center(private)
        dx, dy = (q[0]-p[0])/width, (q[1]-p[1])/length
    def room_x(kind):
        rs = [r for r in rectangles if r.room_type == kind]
        return center(rs)[0]/width if rs else 0.
    raw = [dx, dy, len(halls), room_x("garage"), room_x("veranda"),
           spread([r for r in rectangles if r.room_type != HALLWAY]), spread(halls)]
    # Out-of-bounds proposals still get a cell; archive ranges are bounded.
    return raw, [max(a["range"][0], min(a["range"][1], v)) if a["applicable"] else 0.
                 for a, v in zip(axes, raw, strict=True)]
