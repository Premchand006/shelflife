"""This project's own rule: recompile if the 14-day median gives more than half a point."""
import math
from statistics import median


def usual(days):
    """The median rate. A part that is broken today counts as broken, whatever its history."""
    if days[-1] is None:
        return 0.5
    return median(x for x in days if x is not None)  # days when it was broken are left out


def chance(circuit, history):
    """Chance that no gate and no readout fails."""
    rate = {kind: {part: usual(days) for part, days in parts.items()} for kind, parts in history.items()}
    total = 0.0
    for part, uses in circuit["cz"].items():
        total += uses * math.log1p(-min(rate["cz"][part], 0.999))
    for part, uses in circuit["sx"].items():
        total += uses * math.log1p(-min(rate["sx"][part], 0.999))
    for part, uses in circuit["measure"].items():
        error = (rate["read_0_as_1"][part] + rate["read_1_as_0"][part]) / 2
        total += uses * math.log1p(-min(error, 0.999))
    return math.exp(total)


def decide(history, old, new):
    return chance(new, history) - chance(old, history) > 0.005
