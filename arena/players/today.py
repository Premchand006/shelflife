"""Recompile if today's published error rates say that the new circuit is better."""
import math


def chance(circuit, history):
    """Chance that no gate and no readout fails, on the last day. None means reported as broken."""
    today = {kind: {part: 0.5 if days[-1] is None else days[-1] for part, days in parts.items()}
             for kind, parts in history.items()}
    total = 0.0
    for part, uses in circuit["cz"].items():
        total += uses * math.log1p(-min(today["cz"][part], 0.999))
    for part, uses in circuit["sx"].items():
        total += uses * math.log1p(-min(today["sx"][part], 0.999))
    for part, uses in circuit["measure"].items():
        error = (today["read_0_as_1"][part] + today["read_1_as_0"][part]) / 2
        total += uses * math.log1p(-min(error, 0.999))
    return math.exp(total)


def decide(history, old, new):
    return chance(new, history) > chance(old, history)
