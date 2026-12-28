"""Benchmark circuits, compiled versions, and the same-job proof."""

from __future__ import annotations

import math
import os
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from functools import lru_cache

import numpy as np
from mqt import qcec
from mqt.qcec.pyqcec import EquivalenceCriterion as EC
from qiskit import QuantumCircuit
from qiskit.circuit.library import CZGate, Measure, RZGate, SXGate, XGate
from qiskit.circuit import Parameter
from qiskit.transpiler import InstructionProperties, PassManager, Target, generate_preset_pass_manager
from qiskit.transpiler.passes import (CommutativeCancellation, CommutativeInverseCancellation,
                                      Optimize1qGatesDecomposition)

from .chip import Snapshot

BASIS = ("rz", "sx", "x", "cz")
REWRITES = ("none", "commute", "inverse", "prune")
PROVEN = {EC.equivalent, EC.equivalent_up_to_global_phase, EC.equivalent_up_to_phase}


# ---------------------------------------------------------------- benchmark mix

def ghz(n):
    qc = QuantumCircuit(n, name=f"ghz-{n}")
    qc.h(0)
    for i in range(n - 1):
        qc.cx(i, i + 1)
    qc.measure_all()
    return qc, frozenset({0, 2**n - 1})


def bernstein_vazirani(n):
    """n - 1 secret bits (alternating 1101...) plus one ancilla."""
    secret = [1 if i % 3 != 2 else 0 for i in range(n - 1)]
    qc = QuantumCircuit(n, name=f"bv-{n}")
    qc.x(n - 1)
    qc.h(range(n))
    for i, bit in enumerate(secret):
        if bit:
            qc.cx(i, n - 1)
    qc.h(range(n))
    qc.measure_all()
    return qc, frozenset({sum(b << i for i, b in enumerate(secret)) | (1 << (n - 1))})


def qft_roundtrip(n):
    """QFT, a phase ramp that encodes a number, then inverse QFT."""
    value = (2**n) // 3
    qc = QuantumCircuit(n, name=f"qft-{n}")
    qc.h(range(n))
    for q in range(n):
        qc.p(2 * math.pi * value * 2**q / 2**n, q)
    for i in range(n // 2):
        qc.swap(i, n - 1 - i)
    for j in range(n):
        for k in range(j):
            qc.cp(-math.pi / 2 ** (j - k), k, j)
        qc.h(j)
    qc.measure_all()
    return qc, frozenset({value})


def grover(n):
    """Grover search for the all-ones string; 2 rounds."""
    qc = QuantumCircuit(n, name=f"grover-{n}")
    qc.h(range(n))
    for _ in range(2):
        qc.h(n - 1); qc.mcx(list(range(n - 1)), n - 1); qc.h(n - 1)
        qc.h(range(n)); qc.x(range(n))
        qc.h(n - 1); qc.mcx(list(range(n - 1)), n - 1); qc.h(n - 1)
        qc.x(range(n)); qc.h(range(n))
    qc.measure_all()
    return qc, frozenset({2**n - 1})


MAKERS = {"ghz": ghz, "bv": bernstein_vazirani, "qft": qft_roundtrip, "grover": grover}
QBENCH_MIX = ("ghz-3", "ghz-5", "ghz-8", "bv-4", "bv-6", "bv-8",
              "grover-3", "grover-4", "grover-5", "qft-3", "qft-5", "qft-7")
TASKS = ("ghz-5", "ghz-8", "bv-4", "bv-6", "bv-8", "qft-4", "qft-5")


@lru_cache(maxsize=None)
def benchmark(name: str) -> tuple[QuantumCircuit, frozenset[int]]:
    """A named circuit and the outcomes that count as correct for one shot."""
    kind, n = name.split("-")
    return MAKERS[kind](int(n))


# ------------------------------------------------------------------- versions

@dataclass(frozen=True)
class Version:
    """Everything needed to rebuild one compiled circuit."""

    layout: tuple[int, ...] | None  # None lets Qiskit choose
    level: int = 1
    seed: int = 0
    rewrite: str = "none"

    def to_dict(self):
        return asdict(self)


def target_for(snap: Snapshot) -> Target:
    """Qiskit target carrying the published error rates; failed parts are left out."""
    t = Target(num_qubits=len(snap.t1))
    ok, eok = np.flatnonzero(snap.qubit_ok), np.flatnonzero(snap.edge_ok)
    P = InstructionProperties
    t.add_instruction(RZGate(Parameter("t")), {(int(q),): P(error=0.0, duration=0.0) for q in ok})
    for gate in (SXGate(), XGate()):
        t.add_instruction(gate, {(int(q),): P(error=float(snap.sx[q]), duration=32e-9) for q in ok})
    t.add_instruction(Measure(), {(int(q),): P(error=float((snap.p01[q] + snap.p10[q]) / 2),
                                               duration=1.5e-6) for q in ok})
    cz = {}
    for e in eok:
        a, b = map(int, snap.edges[e])
        cz[(a, b)] = cz[(b, a)] = P(error=float(snap.cz[e]), duration=68e-9)
    t.add_instruction(CZGate(), cz)
    return t


def layout_problem(layout, n_logical: int, snap: Snapshot) -> str | None:
    """Why a proposed layout cannot be used, or None if it is valid."""
    if len(layout) != n_logical:
        return f"needs {n_logical} qubits, got {len(layout)}"
    if any(isinstance(q, bool) or not isinstance(q, int) for q in layout):
        return "qubits must be integers"
    if len(set(layout)) != len(layout):
        return "a qubit is used twice"
    if any(not 0 <= q < len(snap.t1) for q in layout):
        return "a qubit is not on the chip"
    if not all(snap.qubit_ok[list(layout)]):
        return "a qubit is unavailable"
    members, seen, stack = set(layout), {layout[0]}, [layout[0]]
    nbr = {q: set() for q in layout}
    for (a, b), ok in zip(snap.edges.tolist(), snap.edge_ok):
        if ok and a in members and b in members:
            nbr[a].add(b); nbr[b].add(a)
    while stack:
        for r in nbr[stack.pop()] - seen:
            seen.add(r); stack.append(r)
    return None if seen == members else "the qubits are not connected"


class CompileError(RuntimeError):
    """Qiskit could not compile this version."""


def compile_version(task: str, v: Version, target: Target) -> QuantumCircuit:
    """Compile one version. Qiskit's Rust router can panic, and that error is not an
    ordinary ``Exception``, so it is converted here instead of ending a whole run."""
    try:
        return _compile(task, v, target)
    except BaseException as exc:
        if type(exc).__name__ == "PanicException":
            raise CompileError(f"Qiskit crashed: {exc}") from None
        raise


def _compile(task: str, v: Version, target: Target) -> QuantumCircuit:
    if v.rewrite not in REWRITES:
        raise ValueError(f"unknown rewrite {v.rewrite!r}")
    qc, _ = benchmark(task)
    pm = generate_preset_pass_manager(
        optimization_level=v.level, target=target, seed_transpiler=v.seed,
        initial_layout=list(v.layout) if v.layout else None)
    out = pm.run(qc)
    if v.rewrite == "prune":
        return prune_dead_gates(task, out)
    if v.rewrite != "none":
        first = CommutativeCancellation(target=target) if v.rewrite == "commute" \
            else CommutativeInverseCancellation()
        layout = out.layout
        out = PassManager([first, Optimize1qGatesDecomposition(target=target)]).run(out)
        out._layout = layout  # these passes never move qubits
    return out


def prune_dead_gates(task: str, compiled: QuantumCircuit) -> QuantumCircuit:
    """Drop every cz whose removal is proven harmless.

    Routing through a spare qubit can leave gates that only ever act on |0>.
    """
    if len(used_qubits(compiled)) == benchmark(task)[0].num_qubits:
        return compiled
    k = len(compiled.data) - 1
    while k >= 0:
        if compiled.data[k].operation.name == "cz":
            trial = compiled.copy()
            del trial.data[k]
            if check_same_job(task, trial)[0]:
                compiled = trial
        k -= 1
    return compiled


def used_qubits(c: QuantumCircuit) -> tuple[int, ...]:
    return tuple(sorted({c.find_bit(q).index for i in c.data
                         if i.operation.name != "barrier" for q in i.qubits}))


@contextmanager
def _quiet_stderr():
    """Hide text that QCEC's C++ code writes straight to stderr. SHELFLIFE_VERBOSE=1 shows it."""
    if os.environ.get("SHELFLIFE_VERBOSE") == "1":
        yield
        return
    if sys.stderr is not None:
        sys.stderr.flush()
    try:
        saved = os.dup(2)
    except OSError:  # started without a stderr, so there is nothing to hide
        yield
        return
    sink = os.open(os.devnull, os.O_WRONLY)
    os.dup2(sink, 2)
    try:
        yield
    finally:
        os.dup2(saved, 2)
        os.close(saved)
        os.close(sink)


def prove(original: QuantumCircuit, compiled: QuantumCircuit, timeout: float = 30.0) -> tuple[bool, str]:
    """Prove that two circuits do the same job. Anything short of proof fails."""
    try:
        # parallel=False: QCEC's threaded mode has aborted the whole process here
        with _quiet_stderr():
            verdict = qcec.verify(original, compiled, timeout=timeout, parallel=False).equivalence
    except Exception as exc:  # an unreadable circuit must never be approved
        return False, f"error: {type(exc).__name__}"
    return verdict in PROVEN, verdict.name


def check_same_job(task: str, compiled: QuantumCircuit, timeout: float = 30.0) -> tuple[bool, str]:
    """Prove the compiled circuit equals the original. Anything short of proof fails."""
    return prove(benchmark(task)[0], compiled, timeout)
