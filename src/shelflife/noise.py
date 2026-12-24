"""Exact noisy success probabilities, computed with Aer's density-matrix method."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import RZZGate
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, coherent_unitary_error, depolarizing_error

from .circuits import used_qubits


@dataclass(frozen=True)
class NoiseSpec:
    """Per-qubit and per-edge error rates for one moment in time."""

    sx: np.ndarray
    p01: np.ndarray
    p10: np.ndarray
    cz: dict[tuple[int, int], float]
    over_rotation: dict[tuple[int, int], float] | None = None  # extra ZZ angle on each cz
    crosstalk: dict[tuple[int, int], float] | None = None  # ZZ angle on a spectator edge


def _clip(p, top):
    return float(min(max(p, 0.0), top))


def success_probability(c: QuantumCircuit, correct: frozenset[int], spec: NoiseSpec) -> float:
    """P(one shot gives a correct answer), including gate and readout errors."""
    used = used_qubits(c)
    pos = {p: k for k, p in enumerate(used)}
    n = len(used)
    nm = NoiseModel(basis_gates=["rz", "sx", "x", "cz", "rzz"])
    for p, k in pos.items():
        err = depolarizing_error(_clip(2 * spec.sx[p], 1.0), 1)
        nm.add_quantum_error(err, ["sx", "x"], [k])
    small, measured, edges_used = QuantumCircuit(n), {}, set()
    for inst in c.data:
        name = inst.operation.name
        q = [c.find_bit(x).index for x in inst.qubits]
        if name == "barrier":
            continue
        if name == "measure":
            measured[c.find_bit(inst.clbits[0]).index] = pos[q[0]]
            continue
        small.append(inst.operation, [pos[x] for x in q])
        if name == "cz":
            edges_used.add((min(q), max(q)))
            if spec.crosstalk:
                for (a, b), angle in spec.crosstalk.items():
                    # one end is in the gate, the other is an active bystander
                    if (a in q) != (b in q) and a in pos and b in pos:
                        small.append(RZZGate(angle, label="xtalk"), [pos[a], pos[b]])
    for a, b in edges_used:
        # average gate infidelity e corresponds to depolarizing parameter 4e/3
        err = depolarizing_error(_clip(spec.cz[(a, b)] * 4 / 3, 1.0), 2)
        if spec.over_rotation:
            err = coherent_unitary_error(
                RZZGate(spec.over_rotation[(a, b)]).to_matrix()).compose(err)
        for pair in ([pos[a], pos[b]], [pos[b], pos[a]]):
            nm.add_quantum_error(err, ["cz"], pair)
    small.save_probabilities(label="p")
    sim = AerSimulator(method="density_matrix", noise_model=nm, max_parallel_threads=1)
    probs = np.asarray(sim.run(small, shots=1).result().data(0)["p"]).reshape((2,) * n)
    # axis i of the reshaped array is qubit n-1-i; apply each readout confusion matrix
    for p, k in pos.items():
        m = np.array([[1 - spec.p10[p], spec.p01[p]], [spec.p10[p], 1 - spec.p01[p]]])
        probs = np.moveaxis(np.tensordot(m, probs, axes=(1, n - 1 - k)), 0, n - 1 - k)
    flat, total = probs.reshape(-1), 0.0
    index = np.arange(2**n)
    outcome = np.zeros(2**n, dtype=np.int64)
    for clbit, k in measured.items():
        outcome |= ((index >> k) & 1) << clbit
    total = flat[np.isin(outcome, list(correct))].sum()
    return float(min(max(total, 0.0), 1.0))
