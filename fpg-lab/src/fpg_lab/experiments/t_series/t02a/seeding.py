"""Zone-guided fresh seeds for the T02A sequence-pair decoder."""
from dataclasses import replace


def initialize_seed(encoding, rng, settings):
    """Return a genome and its seed source; do not alter elite mutations."""
    percent = settings["guided_percent"]
    # At 0% preserve the exact RNG sequence of the original initializer.
    if percent == 0 or (percent < 100 and rng.random() * 100 >= percent):
        return encoding.initialize(rng), "random"

    genome = encoding.initialize(rng)
    count = settings["zone_count_per_axis"]
    zones = settings["valid_zones"]
    targets = []
    for slot in encoding.slots:
        preferred = zones.get(slot.room_type.value)
        i, j = rng.choice(preferred) if preferred else (
            rng.randint(1, count), rng.randint(1, count))
        targets.append(((i - 1 + rng.random()) * encoding.width / count,
                        (j - 1 + rng.random()) * encoding.length / count))

    # The decoder puts same-order pairs left/right and reversed-order pairs
    # front/back. These projections encode the dominant relative direction.
    first = tuple(sorted(range(encoding.n), key=lambda i: targets[i][0] + targets[i][1]))
    second = tuple(sorted(range(encoding.n), key=lambda i: targets[i][0] - targets[i][1]))
    base = replace(genome, first=first, second=second, offset_x=0., offset_y=0.)
    rectangles = encoding.decode(base)
    active_targets = targets[:len(rectangles)]  # decoder returns active slot order

    # Fit a single translation towards the sampled centers, clipped to
    # available floor slack. The decoder still owns geometry and feasibility.
    def fit(axis, slack, fallback):
        if slack <= 0:
            return fallback
        delta = sum(p[axis] - r.center[axis] for p, r in zip(active_targets, rectangles))
        return min(1., max(0., delta / (len(rectangles) * slack)))

    slack_x = encoding.width - max(r.right for r in rectangles)
    slack_y = encoding.length - max(r.back for r in rectangles)
    return replace(base, offset_x=fit(0, slack_x, genome.offset_x),
                   offset_y=fit(1, slack_y, genome.offset_y)), "guided_random"
