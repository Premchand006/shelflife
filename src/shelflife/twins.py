"""Twin panel: score every version under three noise models, not just one (R6)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from qiskit import QuantumCircuit

from .chip import Replay
from .noise import NoiseSpec, success_probability
from .world import published_spec

TWINS = ("published", "pessimistic", "two_week_median")
PESSIMISTIC_CZ = 2.5  # average real-chip factor, from experiments/calibrate_faults.py


def panel(view: Replay) -> dict[str, NoiseSpec]:
    """Three opinions about today's chip, all built from published data only."""
    today = view.published()
    past = [view.published(d) for d in range(max(0, view.today - 13), view.today + 1)]
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns stay NaN
            med = {k: np.nanmedian([getattr(s, k) for s in past], axis=0)
                   for k in ("sx", "p01", "p10", "cz")}
    from dataclasses import replace
    steady = replace(today, **med)
    return {"published": published_spec(today),
            "pessimistic": published_spec(today, PESSIMISTIC_CZ),
            "two_week_median": published_spec(steady, PESSIMISTIC_CZ)}


@dataclass(frozen=True)
class GateCounts:
    """What a compiled circuit uses, enough for a fast estimate."""

    sx: dict[int, int]
    cz: dict[tuple[int, int], int]
    measured: tuple[int, ...]

    @classmethod
    def of(cls, c: QuantumCircuit) -> "GateCounts":
        sx: dict[int, int] = {}
        cz: dict[tuple[int, int], int] = {}
        measured = []
        for i in c.data:
            q = [c.find_bit(x).index for x in i.qubits]
            if i.operation.name in ("sx", "x"):
                sx[q[0]] = sx.get(q[0], 0) + 1
            elif i.operation.name == "cz":
                e = (min(q), max(q))
                cz[e] = cz.get(e, 0) + 1
            elif i.operation.name == "measure":
                measured.append(q[0])
        return cls(sx, cz, tuple(measured))

    def estimate(self, spec: NoiseSpec) -> float:
        """Product-of-successes estimate; ranks versions about 100x faster than simulation."""
        s = sum(n * np.log1p(-min(2 * spec.sx[q], 0.99)) for q, n in self.sx.items())
        s += sum(n * np.log1p(-min(spec.cz[e] * 4 / 3, 0.99)) for e, n in self.cz.items())
        s += sum(np.log1p(-min((spec.p01[q] + spec.p10[q]) / 2, 0.99)) for q in self.measured)
        return float(np.exp(s))


def simulate_panel(c: QuantumCircuit, correct, specs: dict[str, NoiseSpec]) -> dict[str, float]:
    return {name: success_probability(c, correct, s) for name, s in specs.items()}
