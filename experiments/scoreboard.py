"""How do compilers' choices hold up as a chip changes? Replayed from real IBM calibration data.

    uv run --group bench python experiments/scoreboard.py    -> results/scoreboard.json

Each tool compiles 12 circuits every 14 days on the two tuning chips, seeing only what was
published by that day. Each choice is then scored on the rates published 1, 2, 4, 8, 15 and 29
days later, which is the next day's data after 0, 1, 3, 7, 14 and 28 days.

mapomatic's layouts come from mapomatic itself. Its cost is computed here with NumPy, because its
own Python loop is slow, and compared with its own answer on a sample of cases.
"""
import json
import platform
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import CZGate, RZGate, SXGate, XGate
from qiskit.transpiler import CouplingMap, InstructionProperties, Layout, Target, TranspileLayout
from qiskit.transpiler import generate_preset_pass_manager
from scipy.optimize import linear_sum_assignment

from decide_test import true_spec
from shelflife import MAX_WORKERS
from shelflife.chip import ROOT, TUNING_CHIPS, ChipHistory
from shelflife.circuits import QBENCH_MIX, benchmark, prove, target_for, used_qubits
from shelflife.decide import WINDOW, rates
from shelflife.noise import success_probability

OUT = ROOT / "results" / "scoreboard.json"
AGES, STEP, BLOCK, DRAWS = (0, 1, 3, 7, 14, 28), 14, 28, 2000
TOOLS = {
    "plain": "Qiskit level 3, no error data",
    "qiskit": "Qiskit level 3, that day's error data",
    "mapomatic": "mapomatic, that day's error data",
    "tket": "tket, noise-aware placement",
    "history": "Qiskit level 3, re-placed on 14-day history"}
NOTES = {"tket": "settings not yet reviewed by tket users"}


def compile_days(n_days):
    return range(20, n_days - 1 - max(AGES), STEP)


# ------------------------------------------------------------------- Qiskit

def qiskit3(qc, target):
    return generate_preset_pass_manager(3, target=target, seed_transpiler=0).run(qc)


def without_errors(target):
    """The same working qubits and links, with every error rate and duration removed."""
    out = Target(num_qubits=target.num_qubits)
    for name in target.operation_names:
        out.add_instruction(target.operation_from_name(name), {q: InstructionProperties() for q in target[name]})
    return out


# --------------------------------------- moving a compiled circuit to other qubits

def parts(c):
    """The compiled circuit on its own qubits, as [connected qubits..., lone qubits...]."""
    used, linked = used_qubits(c), set()
    for i in c.data:
        if i.operation.name == "cz":
            linked |= {c.find_bit(q).index for q in i.qubits}
    return [q for q in used if q in linked], [q for q in used if q not in linked]


def cost_tables(r, n):
    """log(1 - error) for each gate kind, as arrays indexed by qubit. Missing links are broken."""
    cz = np.full((n, n), np.log(0.5))
    for (a, b), e in r["cz"].items():
        cz[a, b] = cz[b, a] = np.log1p(-min(e, 0.999))
    return dict(cz=cz, sx=np.log1p(-np.minimum(r["sx"], 0.999)), ro=np.log1p(-np.minimum(r["ro"], 0.999)))


def layout_costs(c, qubits, layouts, t):
    """log of the chance that nothing fails, for every row of `layouts` (qubits[k] -> layouts[:, k])."""
    at, count = {q: k for k, q in enumerate(qubits)}, Counter()
    for i in c.data:
        q = tuple(at.get(c.find_bit(x).index) for x in i.qubits)
        if None in q or i.operation.name in ("rz", "barrier"):
            continue
        count[({"x": "sx", "measure": "ro"}.get(i.operation.name, i.operation.name), *q)] += 1
    total = np.zeros(len(layouts))
    for (kind, *q), n in count.items():
        total += n * t[kind][tuple(layouts[:, k] for k in q)]
    return total


def candidates(c, linked, h, day):
    """Every way to place the connected qubits on working parts of the chip, from mapomatic."""
    import mapomatic
    snap = h.snapshot(day)
    small, at = QuantumCircuit(len(linked)), {q: k for k, q in enumerate(linked)}
    for i in c.data:
        if i.operation.name == "cz":
            small.cz(*(at[c.find_bit(q).index] for q in i.qubits))
    cmap = CouplingMap()
    for q in range(h.n_qubits):
        cmap.add_physical_qubit(q)
    for a, b in snap.edges[snap.edge_ok].tolist():
        cmap.add_edge(a, b)
        cmap.add_edge(b, a)
    return np.array(mapomatic.matching_layouts(small, cmap)), np.flatnonzero(snap.qubit_ok)


def best_place(c, h, day, r):
    """The exact best placement under `r`, as {old qubit: new qubit}, and its cost.

    Lone qubits have no links, so for a given place of the others they are an assignment problem.
    Layouts are taken from best to worst until even perfect lone qubits could not catch up.
    """
    linked, lone = parts(c)
    layouts, working = candidates(c, linked, h, day)
    t = cost_tables(r, h.n_qubits)
    costs = layout_costs(c, linked, layouts, t)
    if not lone:
        k = int(np.argmax(costs))
        return dict(zip(linked, layouts[k].tolist())), float(costs[k])
    single = np.array([layout_costs(c, [q], working[:, None], t) for q in lone])
    best, limit = (-np.inf, None), single.max(axis=1).sum()
    for k in np.argsort(-costs, kind="stable"):
        if costs[k] + limit <= best[0]:
            break
        free = ~np.isin(working, layouts[k])
        row, col = linear_sum_assignment(-single[:, free])
        total = costs[k] + single[:, free][row, col].sum()
        if total > best[0]:
            best = total, dict(zip(linked + lone, layouts[k].tolist() + working[free][col].tolist()))
    return best[1], float(best[0])


def move(c, place):
    """The same circuit on other qubits, with its layout moved too, so it can still be proven."""
    n = c.num_qubits
    spare_from = [q for q in range(n) if q not in place]
    spare_to = sorted(set(range(n)) - set(place.values()), key=lambda q: (q not in spare_from, q))
    full = place | dict(zip(spare_from, spare_to))
    out = QuantumCircuit(*c.qregs, *c.cregs)
    for i in c.data:
        out.append(i.operation, [out.qubits[full[c.find_bit(q).index]] for q in i.qubits], i.clbits)
    old, final = c.layout, None
    if old.final_layout is not None:
        ends = old.final_layout.get_virtual_bits()
        final = Layout({out.qubits[full[c.find_bit(q).index]]: full[p] for q, p in ends.items()})
    out._layout = TranspileLayout(
        Layout({v: full[p] for v, p in old.initial_layout.get_virtual_bits().items()}),
        old.input_qubit_mapping, final, old._input_qubit_count, list(out.qubits))
    return out


class StandIn:
    """The few parts of an IBM backend that mapomatic's own cost function asks for."""

    def __init__(self, r):
        self.r, self.basis_gates = r, ["rz", "sx", "x", "cz"]

    def configuration(self):
        return self

    def properties(self):
        return self

    def gate_error(self, name, q):
        return self.r["cz"].get((min(q), max(q)), 0.5) if name == "cz" else self.r["sx"][q]

    def readout_error(self, q):
        return self.r["ro"][q]


def compare_with_mapomatic(job):
    """Our best cost against mapomatic's own best answer, over the same layouts."""
    import mapomatic
    chip, task, day = job
    h, qc = ChipHistory(chip), benchmark(task)[0]
    c, r = qiskit3(qc, target_for(h.snapshot(day))), rates(h, day)
    linked, lone = parts(c)
    if lone:
        return None  # mapomatic would list every place for the lone qubits too
    layouts, _ = candidates(c, linked, h, day)
    if len(layouts) * len(c.data) > 2_000_000:
        return None  # too slow in plain Python
    small, at = QuantumCircuit(len(linked), len(c.clbits)), {q: k for k, q in enumerate(linked)}
    for i in c.data:
        if i.operation.name != "barrier":
            small.append(i.operation, [at[c.find_bit(q).index] for q in i.qubits], [c.find_bit(b).index for b in i.clbits])
    theirs = mapomatic.evaluate_layouts(small, layouts.tolist(), StandIn(r))[0]
    place, ours = best_place(c, h, day, r)
    return dict(chip=chip, circuit=task, day=day, layouts=len(layouts), mapomatic=float(theirs[1]),
                numpy=float(-np.expm1(ours)), same_layout=theirs[0] == [place[q] for q in linked])


# --------------------------------------------------------------------- tket

def tket(qc, h, day):
    """pytket-qiskit's own level 2 recipe, with noise-aware placement as its mapping step."""
    from pytket.architecture import Architecture
    from pytket.circuit import Node, OpType
    from pytket.extensions.qiskit import qiskit_to_tk
    from pytket.passes import (AutoRebase, AutoSquash, CliffordSimp, DecomposeBoxes, FullPeepholeOptimise,
                               KAKDecomposition, NaivePlacementPass, PlacementPass, RemoveRedundancies, RoutingPass,
                               SequencePass, SynthesiseTket)
    from pytket.placement import NoiseAwarePlacement
    snap = h.snapshot(day)
    edges = snap.edges[snap.edge_ok].tolist()
    keep = largest_part(edges)  # tket fails if the chip is in several parts
    edges = [e for e in edges if e[0] in keep]
    arch = Architecture([(Node(a), Node(b)) for a, b in edges])
    cz = {tuple(e): float(v) for e, v in zip(snap.edges.tolist(), snap.cz)}
    placer = NoiseAwarePlacement(
        arch, node_errors={Node(q): float(snap.sx[q]) for q in keep},
        link_errors={(Node(x), Node(y)): cz[a, b] for a, b in edges for x, y in ((a, b), (b, a))},
        readout_errors={Node(q): float((snap.p01[q] + snap.p10[q]) / 2) for q in keep},
        timeout=60_000)  # milliseconds; the default of 1 second makes the answer depend on the computer
    basis = {OpType.Rz, OpType.SX, OpType.X, OpType.CZ}
    circuit = qiskit_to_tk(qc)
    SequencePass([
        DecomposeBoxes(), FullPeepholeOptimise(), AutoRebase(basis),
        PlacementPass(placer), RoutingPass(arch), NaivePlacementPass(arch),
        KAKDecomposition(allow_swaps=False), CliffordSimp(False), SynthesiseTket(),
        AutoRebase(basis), AutoSquash({OpType.Rz, OpType.SX, OpType.X}), RemoveRedundancies()]).apply(circuit)
    out, bits = QuantumCircuit(h.n_qubits, len(qc.clbits)), {}
    for k, b in enumerate(qc.clbits):
        reg = qc.find_bit(b).registers[0]
        bits[reg[0].name, reg[1]] = k
    allowed = {tuple(e) for e in edges}
    for cmd in circuit.get_commands():
        kind, q = cmd.op.type, [x.index[0] for x in cmd.qubits]
        if kind == OpType.Barrier:
            continue
        if kind == OpType.Measure:
            out.measure(q[0], bits[cmd.bits[0].reg_name, cmd.bits[0].index[0]])
        elif kind == OpType.CZ:
            if tuple(sorted(q)) not in allowed:
                raise RuntimeError("tket used a link that does not exist")
            out.append(CZGate(), q)
        else:
            gate = {OpType.Rz: lambda: RZGate(float(cmd.op.params[0]) * np.pi), OpType.SX: SXGate, OpType.X: XGate}
            out.append(gate[kind](), q)
    return out


def largest_part(edges):
    near, best, seen = {}, set(), set()
    for a, b in edges:
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    for start in sorted(near):
        if start in seen:
            continue
        found, stack = {start}, [start]
        while stack:
            for q in near[stack.pop()] - found:
                found.add(q)
                stack.append(q)
        seen |= found
        best = max(best, found, key=len)
    return best


def distribution(c):
    """Exact chance of each result, without noise."""
    from qiskit.quantum_info import Statevector
    used = used_qubits(c)
    at, small, reads = {q: k for k, q in enumerate(used)}, QuantumCircuit(len(used)), {}
    for i in c.data:
        q = [at[c.find_bit(x).index] for x in i.qubits if i.operation.name != "barrier"]
        if i.operation.name == "measure":
            reads[c.find_bit(i.clbits[0]).index] = q[0]
        elif q:
            small.append(i.operation, q)
    p, index = Statevector(small).probabilities(), np.arange(2 ** len(used))
    outcome = sum(((index >> k) & 1) << bit for bit, k in reads.items())
    return np.bincount(outcome, weights=p, minlength=2 ** len(c.clbits))


def same_distribution(a, b):
    return bool(np.abs(distribution(a) - distribution(b)).max() < 1e-7)


# --------------------------------------------------------------------- study

def rows_for(job):
    """Success of every tool's choice at every age, for one circuit on one chip."""
    chip, task = job
    h, (qc, correct), rows, log = ChipHistory(chip), benchmark(task), [], {t: Counter() for t in TOOLS}
    for d in compile_days(h.n_days):
        target, base = target_for(h.snapshot(d)), {}

        def attempt(tool, work):
            try:
                c = work()
                ok = same_distribution(qc, c) if tool == "tket" else prove(qc, c)[0]
                reason = None if ok else "not shown to do the same job"
            except BaseException as exc:
                if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
                    raise
                reason = f"crashed: {type(exc).__name__}"
            log[tool][reason or "ok"] += 1
            if reason is None:
                base[tool] = c

        attempt("plain", lambda: qiskit3(qc, without_errors(target)))
        attempt("qiskit", lambda: qiskit3(qc, target))
        # both re-placements start from the same circuit, so only the data they use differs
        attempt("mapomatic", lambda: move(base["qiskit"], best_place(base["qiskit"], h, d, rates(h, d))[0]))
        attempt("history", lambda: move(base["qiskit"], best_place(base["qiskit"], h, d, rates(h, d, WINDOW))[0]))
        attempt("tket", lambda: tket(qc, h, d))
        for age in AGES:
            spec = true_spec(h, d + age + 1)
            rows += [dict(chip=chip, circuit=task, day=d, age=age, tool=t,
                          success=round(success_probability(c, correct, spec), 6)) for t, c in base.items()]
    return rows, log


def summary(rows, seed=0):
    """Mean points above Qiskit without error data, with 95% ranges from a bootstrap over
    4-week blocks of compile days within each chip. Only cases that both tools completed count."""
    rng, key = np.random.default_rng(seed), lambda r: (r["chip"], r["circuit"], r["day"], r["age"])
    base, out = {key(r): r["success"] for r in rows if r["tool"] == "plain"}, {}
    for tool in TOOLS:
        out[tool] = {}
        for age in AGES:
            mine = [r for r in rows if r["tool"] == tool and r["age"] == age and key(r) in base]
            if not mine:
                continue
            gain = np.array([100 * (r["success"] - base[key(r)]) for r in mine])
            total, size = np.zeros(DRAWS), np.zeros(DRAWS)
            for chip in TUNING_CHIPS:
                block = {}
                for g, r in zip(gain, mine):
                    if r["chip"] == chip:
                        block.setdefault((r["day"] - 20) // BLOCK, []).append(g)
                if block:
                    sums, sizes = (np.array([f(b) for b in block.values()]) for f in (sum, len))
                    pick = rng.integers(len(block), size=(DRAWS, len(block)))
                    total += sums[pick].sum(axis=1)
                    size += sizes[pick].sum(axis=1)
            out[tool][str(age)] = dict(
                cases=len(mine), success=round(100 * float(np.mean([r["success"] for r in mine])), 2),
                gain=round(float(gain.mean()), 2),
                ci95=[round(float(x), 2) for x in np.quantile(total / size, [.025, .975])])
    return out


if __name__ == "__main__":
    jobs = [(chip, task) for chip in TUNING_CHIPS for task in QBENCH_MIX]
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        check = [x for x in ex.map(compare_with_mapomatic, [(c, t, 132) for c, t in jobs]) if x]
        parts_ = list(ex.map(rows_for, jobs))
    rows = [r for p, _ in parts_ for r in p]
    log = {t: dict(sum((l[t] for _, l in parts_), Counter())) for t in TOOLS}
    worst = max(abs(x["mapomatic"] - x["numpy"]) for x in check)
    print(f"mapomatic check: {len(check)} cases, largest difference in cost {worst:.1e}, "
          f"same layout in {sum(x['same_layout'] for x in check)}")
    if len(check) < 10 or worst > 1e-9:
        raise SystemExit("The NumPy scores do not agree with mapomatic, so nothing was saved.")
    table = summary(rows)
    names = {t: TOOLS[t] + (f" ({NOTES[t]})" if t in NOTES else "") for t in TOOLS}
    for t in TOOLS:
        print(f"{names[t]:<72}" + "".join(f"{v['gain']:>7.2f}" for v in table[t].values()), log[t])
    columns = ("chip", "circuit", "day", "age", "tool", "success")
    data = dict(
        note="Replayed from real IBM calibration data. Nothing here ran on a quantum computer.",
        units="success is a percentage; gain and its 95% range are percentage points above Qiskit level 3 without error data",
        platform=platform.system(),
        versions={p: version(p) for p in ("qiskit", "mapomatic", "pytket", "pytket-qiskit")},
        chips=list(TUNING_CHIPS), circuits=list(QBENCH_MIX), compile_every_days=STEP, ages=list(AGES), tools=names,
        same_job={t: "exact output distribution compared, a check and not a proof" if t == "tket" else "proven with MQT QCEC"
                  for t in TOOLS},
        outcomes=log, mapomatic_check=check, table=table, row_columns=columns)
    text = json.dumps(data, indent=1)
    OUT.write_text(text[:-2] + ',\n "rows": [\n' + ",\n".join(json.dumps([r[c] for c in columns]) for r in rows)
                   + "\n ]\n}\n", encoding="utf-8")
