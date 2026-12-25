import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.circuit.library import XGate
from qiskit.quantum_info import Statevector, random_statevector

from shelflife.budget import BudgetExhausted, ShotBudget
from shelflife.chip import DAILY, ChipHistory
from shelflife.circuits import (QBENCH_MIX, TASKS, Version, benchmark, check_same_job,
                                compile_version, layout_problem, target_for, used_qubits)
from shelflife.noise import NoiseSpec, success_probability
from shelflife.world import FaultModel, HiddenChip, Lab, Runnable, published_spec

needs_data = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


@pytest.fixture(scope="module")
def hist():
    return ChipHistory("ibm_kingston")


@pytest.mark.parametrize("name", sorted(set(QBENCH_MIX + TASKS)))
def test_correct_outcomes_are_correct(name):
    qc, correct = benchmark(name)
    p = Statevector(qc.remove_final_measurements(inplace=False)).probabilities()
    assert p[list(correct)].sum() > (0.45 if name.startswith("grover") else 0.999)
    if name.startswith("grover"):
        assert int(p.argmax()) in correct


def independent_fidelity(task, comp, trials=3):
    """Ground truth without QCEC: worst fidelity over random inputs, spares in |0>."""
    qc = benchmark(task)[0].remove_final_measurements(inplace=False)
    n = qc.num_qubits
    start = comp.layout.initial_index_layout(filter_ancillas=True)
    end = comp.layout.final_index_layout()
    used = sorted(set(used_qubits(comp)) | set(start) | set(end))
    pos = {p: k for k, p in enumerate(used)}
    small = QuantumCircuit(len(used))
    for i in comp.data:
        if i.operation.name not in ("barrier", "measure"):
            small.append(i.operation, [pos[comp.find_bit(x).index] for x in i.qubits])
    place = lambda x, where: sum(((x >> k) & 1) << pos[where[k]] for k in range(n))
    worst = 1.0
    for s in range(trials):
        psi = random_statevector(2**n, seed=s)
        out = psi.evolve(qc).data
        v, w = np.zeros(2 ** len(used), complex), np.zeros(2 ** len(used), complex)
        for x in range(2**n):
            v[place(x, start)], w[place(x, end)] = psi.data[x], out[x]
        worst = min(worst, abs(np.vdot(w, Statevector(v).evolve(small).data)) ** 2)
    return worst


@needs_data
@pytest.mark.parametrize("task", TASKS)
def test_checker_accepts_good_and_rejects_every_broken_circuit(task, hist):
    """Independent simulation decides what counts as broken: deleting a gate that only
    touches an idle |0> qubit is harmless, and the checker may accept that."""
    target, broken = target_for(hist.snapshot(60)), 0
    for v in (Version(None, 3, 1), Version(None, 1, 2, "commute"), Version(None, 2, 3, "inverse"),
              Version(None, 2, 7, "prune")):
        good = compile_version(task, v, target)
        assert check_same_job(task, good)[0]
        assert independent_fidelity(task, good) == pytest.approx(1, abs=1e-9)
        variants = []
        for k in [k for k, i in enumerate(good.data) if i.operation.name == "cz"]:
            bad = good.copy()
            del bad.data[k]
            variants.append(bad)
        first = next(i for i in good.data if i.operation.name == "cz")
        bad = good.copy()
        bad.data.insert(0, type(first)(XGate(), [first.qubits[0]], []))
        variants.append(bad)
        for bad in variants:
            if independent_fidelity(task, bad) < 1 - 1e-7:
                broken += 1
                assert not check_same_job(task, bad)[0]
    assert broken >= 4


@needs_data
def test_prune_removes_only_dead_gates(hist):
    target = target_for(hist.snapshot(60))
    count = lambda c: c.count_ops()["cz"]
    plain = compile_version("bv-8", Version(None, 2, 7, "none"), target)
    pruned = compile_version("bv-8", Version(None, 2, 7, "prune"), target)
    assert count(pruned) < count(plain)
    assert independent_fidelity("bv-8", pruned) == pytest.approx(1, abs=1e-9)


@needs_data
def test_layout_problems_are_named(hist):
    snap = hist.snapshot(60)
    a, b = map(int, snap.edges[np.flatnonzero(snap.edge_ok)[0]])
    assert layout_problem((a, b), 2, snap) is None
    assert "twice" in layout_problem((a, a), 2, snap)
    assert "not on the chip" in layout_problem((a, 999), 2, snap)
    assert "needs" in layout_problem((a,), 2, snap)
    assert "integers" in layout_problem((a, 1.5), 2, snap)
    assert "connected" in layout_problem((0, 150), 2, snap)


@needs_data
def test_noise_free_limit_and_readout(hist):
    snap = hist.snapshot(60)
    c = compile_version("bv-4", Version(None, 3, 1), target_for(snap))
    _, correct = benchmark("bv-4")
    n = len(snap.t1)
    edges = {(int(a), int(b)): 0.0 for a, b in snap.edges}
    clean = NoiseSpec(np.zeros(n), np.zeros(n), np.zeros(n), edges)
    assert success_probability(c, correct, clean) == pytest.approx(1, abs=1e-9)
    # secret 110 plus ancilla 1: three ones and one zero must all read correctly
    ro = NoiseSpec(np.zeros(n), np.full(n, 0.1), np.full(n, 0.02), edges)
    assert success_probability(c, correct, ro) == pytest.approx(0.9**3 * 0.98, abs=1e-9)
    assert success_probability(c, correct, published_spec(snap)) < 1


@needs_data
def test_lab_charges_before_running_and_is_reproducible(hist):
    chip = HiddenChip(hist, FaultModel(), seed=3)
    t = target_for(hist.snapshot(60))
    _, ok = benchmark("bv-4")
    r = [Runnable(str(s), compile_version("bv-4", Version(None, 1, s), t), ok) for s in (1, 2)]
    out = [Lab(chip, ShotBudget(1000), 5).paired_batches(*r, 60, 20, 16, "judge") for _ in range(2)]
    np.testing.assert_array_equal(*out)
    assert np.abs(out[0]).max() <= 1
    lab = Lab(chip, ShotBudget(100), 5)
    with pytest.raises(BudgetExhausted):
        lab.paired_batches(*r, 60, 20, 16, "judge")
    assert lab.budget.spent == 0
