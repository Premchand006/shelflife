"""Explorer: proposes versions. Sources are random, evolution, or the LLM plus evolution."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .chip import Snapshot
from .circuits import REWRITES, Version, layout_problem

IDEA_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["ideas"],
    "properties": {"ideas": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["layout", "level", "rewrite", "why"],
        "properties": {
            "layout": {"type": "array", "items": {"type": "integer"}},
            "level": {"type": "integer", "enum": [1, 2, 3]},
            "rewrite": {"type": "string", "enum": list(REWRITES)},
            "why": {"type": "string"}}}}}}

SYSTEM = (
    "You propose placements of a small quantum circuit on an IBM chip. Reply only with the "
    "requested JSON. A layout lists the physical qubit for logical qubit 0, 1, 2 and so on. "
    "Every layout must use distinct qubits that form one connected group through the listed "
    "couplings. Your ideas are checked and scored by separate code.")


def neighbours(snap: Snapshot) -> dict[int, list[int]]:
    nbr: dict[int, list[int]] = {}
    for (a, b), ok in zip(snap.edges.tolist(), snap.edge_ok):
        if ok:
            nbr.setdefault(a, []).append(b)
            nbr.setdefault(b, []).append(a)
    return nbr


def random_version(n: int, snap: Snapshot, rng: np.random.Generator) -> Version:
    nbr = neighbours(snap)
    while True:
        group = [int(rng.choice(list(nbr)))]
        while len(group) < n:
            edge = sorted({r for q in group for r in nbr[q]} - set(group))
            if not edge:
                break
            group.append(int(rng.choice(edge)))
        if len(group) == n:
            break
    if rng.random() < 0.5:
        group = [group[i] for i in rng.permutation(n)]
    return Version(tuple(group), int(rng.integers(1, 4)), int(rng.integers(1000)),
                   str(rng.choice(REWRITES)))


def mutate(v: Version, n: int, snap: Snapshot, rng: np.random.Generator) -> Version:
    """One small change; retries until the layout is valid."""
    nbr = neighbours(snap)
    for _ in range(30):
        layout, kind = list(v.layout), rng.integers(5)
        if kind == 0:
            i, j = rng.choice(n, 2, replace=False)
            layout[i], layout[j] = layout[j], layout[i]
        elif kind in (1, 2):  # move one qubit next to the rest
            i = int(rng.integers(n))
            rest = [q for k, q in enumerate(layout) if k != i]
            options = sorted({r for q in rest for r in nbr.get(q, [])} - set(layout))
            if not options:
                continue
            layout[i] = int(rng.choice(options))
        elif kind == 3:
            return replace(v, seed=int(rng.integers(1000)), level=int(rng.integers(1, 4)))
        else:
            return replace(v, rewrite=str(rng.choice(REWRITES)))
        if layout_problem(layout, n, snap) is None:
            return replace(v, layout=tuple(layout))
    return replace(v, seed=int(rng.integers(1000)))


def prompt(task: str, qasm: str, n: int, snap: Snapshot, best: list[tuple[Version, float]],
           count: int, seed_region: np.ndarray) -> str:
    """Compact, numeric prompt: about 3,000 tokens."""
    keep = set(seed_region.tolist())
    rows = [f"{a}-{b}:{1e4 * e:.0f}" for (a, b), e, ok in
            zip(snap.edges.tolist(), snap.cz, snap.edge_ok) if ok and a in keep and b in keep]
    qubits = [f"{q}:{1e3 * (snap.p01[q] + snap.p10[q]) / 2:.0f}" for q in sorted(keep) if snap.qubit_ok[q]]
    seen = [f"{list(v.layout)} level {v.level} {v.rewrite} -> {s:.4f}" for v, s in best]
    return (f"Circuit {task}, {n} qubits:\n{qasm}\n\n"
            f"Couplings with cz error (units of 1e-4):\n{' '.join(rows)}\n\n"
            f"Qubits with readout error (units of 1e-3):\n{' '.join(qubits)}\n\n"
            f"Best so far (estimated success):\n" + ("\n".join(seen) or "none yet") +
            f"\n\nGive exactly {count} different ideas. Each layout needs exactly {n} qubits. "
            "Prefer placing logical qubits that interact on coupled physical qubits, with low "
            "error. Try several regions of the chip. Keep each 'why' under 8 words.")


def parse_ideas(reply: dict, n: int, snap: Snapshot, seed: int) -> tuple[list[Version], list[str]]:
    """Valid versions, and the reason each other idea was refused (R4)."""
    good, bad = [], []
    for k, idea in enumerate(reply.get("ideas", [])):
        try:
            layout, level, rewrite = tuple(idea["layout"]), idea["level"], idea["rewrite"]
        except (KeyError, TypeError):
            bad.append("missing fields")
            continue
        problem = layout_problem(layout, n, snap)
        if problem is None and (level not in (1, 2, 3) or rewrite not in REWRITES):
            problem = "unknown level or rewrite"
        if problem:
            bad.append(problem)
        else:
            good.append(Version(layout, level, seed + k, rewrite))
    return good, bad
