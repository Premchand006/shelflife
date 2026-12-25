"""ShelfBench: a simulated chip whose real behaviour is hidden from the agent.

The agent sees published calibration. Running a circuit samples from a hidden
truth: smoothed next-day calibration, multiplied by persistent and drifting
per-edge faults, plus coherent over-rotation and spectator crosstalk.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
from qiskit import QuantumCircuit

from .budget import ShotBudget
from .chip import ChipHistory, Snapshot
from .noise import NoiseSpec, success_probability


@dataclass(frozen=True)
class FaultModel:
    """Size of the hidden faults. Values are fitted by experiments/calibrate_faults.py."""

    cz_scale: float = 2.5
    readout_scale: float = 1.0
    edge_spread: float = 0.5  # persistent, log scale
    drift_spread: float = 0.25  # day to day, log scale
    drift_memory: float = 0.9
    over_rotation: float = 0.03  # radians, standard deviation
    crosstalk: float = 0.03


def published_spec(snap: Snapshot, cz_scale: float = 1.0) -> NoiseSpec:
    fill = lambda a, v: np.where(np.isfinite(a), a, v)
    return NoiseSpec(
        fill(snap.sx, 0.01), fill(snap.p01, 0.1), fill(snap.p10, 0.1),
        {(int(a), int(b)): min(float(e) * cz_scale, 0.5) if np.isfinite(e) else 0.3
         for (a, b), e in zip(snap.edges, snap.cz)})


class HiddenChip:
    """The truth. Agents never receive this object, only ``measure`` results."""

    def __init__(self, history: ChipHistory, faults: FaultModel, seed: int):
        self.history, self.faults = history, faults
        rng = np.random.default_rng([seed, 1])
        e, days = len(history.edges), history.n_days
        persistent = rng.normal(0, faults.edge_spread, e)
        noise = rng.normal(0, 1, (days, e))
        ar = np.zeros((days, e))
        ar[0] = noise[0]
        k = faults.drift_memory
        for d in range(1, days):
            ar[d] = k * ar[d - 1] + np.sqrt(1 - k * k) * noise[d]
        # the mean of exp(normal) is removed so cz_scale is the average factor
        var = faults.edge_spread**2 + faults.drift_spread**2
        self._cz_factor = faults.cz_scale * np.exp(persistent + faults.drift_spread * ar - var / 2)
        self._over = rng.normal(0, faults.over_rotation, e)
        self._xtalk = rng.normal(0, faults.crosstalk, e)
        self._cache: dict[tuple, float] = {}

    @property
    def last_day(self) -> int:
        return self.history.n_days - 3

    def _smooth(self, arr: np.ndarray, day: int, fallback: float) -> np.ndarray:
        """Average the next few published values: single calibrations are noisy."""
        window = arr[day + 1:day + 4]
        ok = np.isfinite(window)
        total = np.where(ok, np.log(np.clip(np.where(ok, window, 1.0), 1e-6, None)), 0).sum(0)
        return np.where(ok.any(0), np.exp(total / np.maximum(ok.sum(0), 1)), fallback)

    def spec(self, day: int) -> NoiseSpec:
        h, f = self.history, self.faults
        cz = np.clip(self._smooth(h.cz, day, 0.1) * self._cz_factor[day], 0, 0.5)
        edges = [(int(a), int(b)) for a, b in h.edges]
        ro = lambda a: np.clip(self._smooth(a, day, 0.1) * f.readout_scale, 0, 0.5)
        return NoiseSpec(self._smooth(h.sx, day, 0.01), ro(h.p01), ro(h.p10),
                         dict(zip(edges, cz.tolist())), dict(zip(edges, self._over.tolist())),
                         dict(zip(edges, self._xtalk.tolist())))

    def true_success(self, key, circuit: QuantumCircuit, correct: frozenset[int], day: int) -> float:
        """Exact success probability. For the simulator and the scorer, never the agent."""
        k = (key, day)
        if k not in self._cache:
            self._cache[k] = success_probability(circuit, correct, self.spec(day))
        return self._cache[k]


@dataclass(frozen=True)
class Runnable:
    """A compiled circuit with a stable key so repeated simulations are cached."""

    key: str
    circuit: QuantumCircuit
    correct: frozenset[int]


class Lab:
    """What the agent may do with the chip: pay shots, get counts of correct answers."""

    def __init__(self, chip: HiddenChip, budget: ShotBudget, seed: int):
        self.__chip = chip
        self.budget = budget
        self.__seed = seed

    def _rng(self, *what) -> np.random.Generator:
        """Randomness tied to what is run, so a resumed run repeats exactly.

        ``purpose`` must therefore be unique for each separate experiment.
        """
        digest = hashlib.sha256(repr((self.__seed, *what)).encode()).digest()
        return np.random.default_rng(int.from_bytes(digest[:16], "big"))

    def probe_edge(self, edge: tuple[int, int], day: int, shots: int, purpose: str,
                   repeats: int = 20) -> tuple[int, int]:
        """Run ``repeats`` cz pairs on one edge; return (shots that survived, shots)."""
        self.budget.charge(purpose, shots)
        spec = self.__chip.spec(day)
        a, b = edge
        readout = (1 - spec.p10[a]) * (1 - spec.p10[b])
        # depolarizing from |00>: survival tends to 1/4; coherent ZZ does not move |00>
        p = readout * (0.25 + 0.75 * (1 - min(spec.cz[edge] * 4 / 3, 1.0)) ** (2 * repeats))
        return int(self._rng(purpose, edge, day).binomial(shots, min(p, 1.0))), shots

    def paired_batches(self, new: Runnable, old: Runnable, day: int, batches: int,
                       shots: int, purpose: str) -> np.ndarray:
        """Per-batch difference in success rate, new minus old, each in [-1, 1].

        The two circuits alternate, with a random order inside each pair, while the
        chip moves linearly from today's state to tomorrow's.
        """
        self.budget.charge(purpose, 2 * batches * shots)
        p = {r.key: (self.__chip.true_success(r.key, r.circuit, r.correct, day),
                     self.__chip.true_success(r.key, r.circuit, r.correct, day + 1))
             for r in (new, old)}
        rng = self._rng(purpose, new.key, old.key, day)
        new_first = rng.random(batches) < 0.5
        slot = np.arange(batches) * 2
        when = lambda first: (slot + np.where(first, 0, 1)) / (2 * batches)
        at = lambda key, t: p[key][0] + (p[key][1] - p[key][0]) * t
        a = rng.binomial(shots, at(new.key, when(new_first)))
        b = rng.binomial(shots, at(old.key, when(~new_first)))
        return (a - b) / shots


class NoGainChip(HiddenChip):
    """Self-check 1: every circuit is exactly as good as the baseline, and drifts with it."""

    def true_success(self, key, circuit, correct, day):
        return 0.7 + 0.1 * float(np.sin(day / 3))


class DriftingGainChip(HiddenChip):
    """Every circuit's gain wanders from day to day around ``centre``; the baseline's does not."""

    baseline: str = "old"
    centre: float = 0.01
    spread: float = 0.03
    memory: float = 0.5

    def true_success(self, key, circuit, correct, day):
        return 0.6 + 0.1 * float(np.sin(day / 3)) + (0.0 if key == self.baseline else self._gain(key)[day])

    def _gain(self, key) -> np.ndarray:
        if key not in self._cache:
            seed = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")
            z, k = np.random.default_rng(seed).normal(size=self.history.n_days), self.memory
            for d in range(1, len(z)):
                z[d] = k * z[d - 1] + np.sqrt(1 - k * k) * z[d]
            self._cache[key] = self.centre + self.spread * z
        return self._cache[key]


class KnownGainChip(HiddenChip):
    """Self-check 2: circuits whose key is planted are better by exactly ``gain``."""

    planted: frozenset[str] = frozenset()
    gain: float = 0.0

    def true_success(self, key, circuit, correct, day):
        return 0.6 + 0.1 * float(np.sin(day / 3)) + (self.gain if key in self.planted else 0.0)
