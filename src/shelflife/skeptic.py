"""Skeptic: buys the tests most likely to change its mind about a claim (R7).

Plain code keeps the score. Every claim's gain is modelled as

    gain_i = twin_i - sum_e s_ie * theta_e + own_i,

with theta_e the unknown log-error of edge e. An A/B test measures gain_i; an edge
probe measures theta_e, which informs every claim (and the baseline) that uses it.
The LLM, a greedy rule or a coin only choose WHICH test to buy.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

TEST_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["tests"],
    "properties": {"tests": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "why"],
        "properties": {"id": {"type": "string"}, "why": {"type": "string"}}}}}}

SYSTEM = (
    "You are a sceptical experimenter. Each claim says a circuit version beats the baseline. "
    "Choose the tests most likely to disprove a claim that would otherwise be promoted. "
    "Reply only with the requested JSON. Separate code runs the tests and draws the conclusions.")

THETA_SD, OWN_SD = 0.5, 0.02


@dataclass(frozen=True)
class Test:
    id: str  # "ab:3" for claim 3, "edge:12-13" for a probe


class Beliefs:
    def __init__(self, twin_gain: np.ndarray, sens: np.ndarray, edges: list[tuple[int, int]],
                 one_shot_var: np.ndarray):
        """``sens[i, e]``: change in claim i's gain per unit log-error of edge e."""
        c, e = sens.shape
        self.edges, self.one_shot_var = edges, one_shot_var
        self.h = np.hstack([-sens, np.eye(c)])  # maps state [theta, own] to gains
        self.mean = np.zeros(e + c)
        self.cov = np.diag([THETA_SD**2] * e + [OWN_SD**2] * c)
        self.prior = np.asarray(twin_gain, float)

    def gains(self) -> tuple[np.ndarray, np.ndarray]:
        return self.prior + self.h @ self.mean, np.sqrt(np.einsum("ij,jk,ik->i", self.h, self.cov, self.h))

    def _row(self, t: Test) -> np.ndarray:
        kind, _, what = t.id.partition(":")
        if kind == "ab":
            return self.h[int(what)]
        row = np.zeros(len(self.mean))
        row[self.edges.index(tuple(map(int, what.split("-"))))] = 1.0
        return row

    def update(self, t: Test, value: float, var: float) -> None:
        row = self._row(t)
        base = self.prior[int(t.id[3:])] if t.id.startswith("ab:") else 0.0
        k = self.cov @ row / (row @ self.cov @ row + var)
        self.mean = self.mean + k * (value - base - row @ self.mean)
        self.cov = self.cov - np.outer(k, row @ self.cov)

    def value_of(self, t: Test, var: float, keep: int, bar: float) -> float:
        """Expected movement of the gains near the promotion line."""
        row = self._row(t)
        move = np.abs(self.h @ self.cov @ row) / math.sqrt(row @ self.cov @ row + var)
        g, sd = self.gains()
        line = max(bar, np.sort(g)[-keep]) if len(g) >= keep else bar
        near = np.exp(-0.5 * ((g - line) / np.maximum(np.hypot(sd, 0.01), 1e-9)) ** 2)
        return float((move * near).sum())


def greedy_choice(b: Beliefs, tests: list[Test], var: dict[str, float], keep: int, bar: float) -> Test:
    return max(tests, key=lambda t: b.value_of(t, var[t.id], keep, bar))


def prompt(b: Beliefs, tests: list[Test], keep: int, count: int, history: list[str]) -> str:
    g, sd = b.gains()
    claims = "\n".join(f"claim {i}: estimated gain {100 * x:+.1f} points, uncertainty {100 * s:.1f}"
                       for i, (x, s) in enumerate(zip(g, sd)))
    probes = []
    for t in tests:
        if t.id.startswith("edge:"):
            j = b.edges.index(tuple(map(int, t.id[5:].split("-"))))
            use = [f"{i}({100 * abs(b.h[i, j]):.1f})" for i in range(len(g)) if abs(b.h[i, j]) > 1e-4]
            probes.append(f"{t.id}: affects claims {', '.join(use)}")
    return (f"The top {keep} claims go to the Judge.\n{claims}\n\n"
            "All tests cost the same. 'ab:N' runs claim N against the baseline directly. "
            "'edge:A-B' measures one coupling's hidden error; numbers in brackets are how many "
            "points that coupling can move each claim.\n" + "\n".join(probes) +
            "\n\nAlready done: " + ("; ".join(history) or "nothing") +
            f"\n\nPick exactly {count} tests, best first. A test may be repeated.")
