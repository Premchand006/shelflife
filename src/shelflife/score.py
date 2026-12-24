"""Fast analytic success estimate for a circuit shape placed on physical qubits."""

from __future__ import annotations

import numpy as np

SX_NS, CZ_NS, READOUT_NS = 32.0, 68.0, 1500.0


def line_paths(edges: np.ndarray, n_qubits: int, length: int) -> np.ndarray:
    """Every simple path of ``length`` connected qubits, one direction each."""
    nbr: list[list[int]] = [[] for _ in range(n_qubits)]
    for a, b in edges:
        nbr[a].append(int(b))
        nbr[b].append(int(a))
    paths = [(q,) for q in range(n_qubits)]
    for _ in range(length - 1):
        paths = [p + (r,) for p in paths for r in nbr[p[-1]] if r not in p]
    return np.array([p for p in paths if p[0] < p[-1]], dtype=np.int32)


def path_edge_ids(edges: np.ndarray, paths: np.ndarray) -> np.ndarray:
    size = int(edges.max()) + 1
    table = np.full((size, size), -1)
    table[edges[:, 0], edges[:, 1]] = table[edges[:, 1], edges[:, 0]] = np.arange(len(edges))
    return table[paths[:, :-1], paths[:, 1:]]


def line_log_success(snap, paths, edge_ids, layers: int = 4, gate_errors: bool = True):
    """log P(no error) for a brickwork circuit on each path; -inf if any part is unavailable."""
    time_us = layers * (SX_NS * 2 + CZ_NS * 2) / 1000
    with np.errstate(divide="ignore", invalid="ignore"):
        qubit = (
            np.log1p(-(snap.p01 + snap.p10) / 2)
            - time_us * (1 / snap.t1 + 1 / snap.t2) / 2
        )
        if gate_errors:
            qubit = qubit + 2 * layers * np.log1p(-snap.sx)
        total = qubit[paths].sum(1)
        if gate_errors:
            total = total + layers * np.log1p(-snap.cz)[edge_ids].sum(1)
    return np.where(np.isfinite(total), total, -np.inf)
