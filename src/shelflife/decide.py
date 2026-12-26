"""Keep or recompile: the rule and the scores behind it."""
import numpy as np

WINDOW, MARGIN = 14, 0.005  # days of history; gain that is too small to call


def rates(h, day: int, window: int = 1) -> dict:
    """Published error rates on `day`: that day's values, or the median of the last `window` days.
    A part that is missing on `day` counts as broken (0.5), whatever its history says."""
    s = slice(max(0, day - window + 1), day + 1)

    def get(a):
        with np.errstate(all="ignore"):
            v = a[day] if window == 1 else np.nanmedian(np.where(np.isfinite(a[day]), a[s], 0.5), axis=0)
        return np.where(np.isfinite(a[day]), v, 0.5)
    return dict(sx=get(h.sx), ro=(get(h.p01) + get(h.p10)) / 2,
                cz=dict(zip(map(tuple, h.edges.tolist()), get(h.cz))))


def score(circuit, r: dict) -> float:
    """Chance that no gate or readout fails. Works at any size, needs no simulation."""
    total = 0.0
    for inst in circuit.data:
        q = [circuit.find_bit(x).index for x in inst.qubits]
        name = inst.operation.name
        if name == "cz":
            total += np.log1p(-min(r["cz"].get((min(q), max(q)), 0.5), 0.999))
        elif name in ("sx", "x"):
            total += np.log1p(-min(r["sx"][q[0]], 0.999))
        elif name == "measure":
            total += np.log1p(-min(r["ro"][q[0]], 0.999))
        elif name not in ("rz", "barrier"):
            raise ValueError(f"unsupported gate: {name}")
    return float(np.exp(total))


def decide(gain: float) -> str:
    """`gain` = score(new) - score(old), both on the 14-day median."""
    if gain <= 0:
        return "KEEP"
    return "RECOMPILE" if gain > MARGIN else "NOT SURE"
