"""The Judge: plain statistics on fresh paired data. No LLM output reaches this module.

e-process: a mixture over bets fixed in advance,

    W_t(m) = sum_j w_j * prod_i (1 + k_j D_i) / (1 + k_j m)^t,   D_i in [-1, 1].

Because the bets never adapt, W is valid for "the AVERAGE gain so far is <= m" even
while the gain drifts (AM-GM; see docs/statistics.md). Adaptive bets are not.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

BETS = np.array([0.01, 0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 0.9])
LOG_WEIGHT = -math.log(len(BETS))


class EProcess:
    """Evidence that the average paired gain exceeds m, for every m at once."""

    def __init__(self) -> None:
        self.n = 0
        self.total = 0.0
        self._sum_log = np.zeros(len(BETS))

    def update(self, diffs) -> "EProcess":
        d = np.asarray(diffs, dtype=float)
        if d.size and (not np.isfinite(d).all() or np.abs(d).max() > 1):
            raise ValueError("paired differences must lie in [-1, 1]")
        self.n += d.size
        self.total += float(d.sum())
        self._sum_log += np.log1p(np.outer(BETS, d)).sum(1)
        return self

    @property
    def mean(self) -> float:
        return self.total / self.n if self.n else 0.0

    def log_e(self, m: float = 0.0) -> float:
        return float(logsumexp(LOG_WEIGHT + self._sum_log - self.n * np.log1p(BETS * m)))

    def lower_bound(self, error: float) -> float:
        """Smallest average gain not rejected at this error level."""
        f = lambda m: self.log_e(m) + math.log(error)
        low = -1 + 1e-9
        if self.n == 0 or f(low) <= 0:
            return -1.0
        return 1.0 if f(1.0) >= 0 else float(brentq(f, low, 1.0, xtol=1e-7))


def e_bh(log_e, tries: int, alpha: float) -> list[int]:
    """Indices approved by e-BH when ``tries`` hypotheses were examined in total.

    Versions that never reached the Judge count as hypotheses with no evidence, so
    more tries always means a higher bar.
    """
    log_e = np.asarray(log_e, dtype=float)
    if tries < len(log_e):
        raise ValueError("tries cannot be smaller than the number of claims")
    order = np.argsort(-log_e, kind="stable")
    best = 0
    for k, i in enumerate(order, start=1):
        if log_e[i] >= math.log(tries / (alpha * k)):
            best = k
    return sorted(int(i) for i in order[:best])


@dataclass(frozen=True)
class Verdict:
    approved: bool
    log_e: float
    mean_gain: float
    lower_bound: float  # e-BY bound if approved, else at level alpha * max(approved, 1) / tries
    batches: int


def judge(processes: list[EProcess], tries: int, alpha: float, min_gain: float) -> list[Verdict]:
    """Approve claims whose average gain over the test window exceeds ``min_gain``."""
    logs = [p.log_e(min_gain) for p in processes]
    chosen = e_bh(logs, tries, alpha) if processes else []
    level = alpha * max(len(chosen), 1) / tries
    return [Verdict(i in chosen, logs[i], p.mean, p.lower_bound(level), p.n)
            for i, p in enumerate(processes)]
