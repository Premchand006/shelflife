"""R2: fit the hidden-fault size so the simulator is as wrong as it is on real chips.

Reference: mean of (simulated - hardware) fidelity over qbench's 12-circuit mix on
two IBM chips is 0.1004, from its published per-circuit table. Here the same mix is
compiled by Qiskit at level 1 (as in qbench) and "simulated" means published noise.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from shelflife import MAX_WORKERS
from shelflife.chip import TUNING_CHIPS, ChipHistory
from shelflife.circuits import QBENCH_MIX, Version, benchmark, compile_version, target_for
from shelflife.noise import success_probability
from shelflife.world import FaultModel, HiddenChip, published_spec

SCALES = (1.0, 2.0, 2.5, 3.0, 3.5, 4.0)


def one(args):
    chip, seed, day = args
    h = ChipHistory(chip)
    snap = h.snapshot(day)
    t, pub = target_for(snap), published_spec(snap)
    out = []
    for name in QBENCH_MIX:
        c = compile_version(name, Version(None, 1, seed), t)
        ok = benchmark(name)[1]
        sim = success_probability(c, ok, pub)
        for s in SCALES:
            truth = HiddenChip(h, replace(FaultModel(), cz_scale=s), seed)
            out.append((chip, name, s, sim - success_probability(c, ok, truth.spec(day))))
    return out


if __name__ == "__main__":
    jobs = [(c, 100 + i, d) for c in TUNING_CHIPS for i, d in enumerate(range(20, 300, 28))]
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        rows = [r for part in ex.map(one, jobs) for r in part]
    gap = {s: np.array([r[3] for r in rows if r[2] == s]) for s in SCALES}
    means = {s: float(g.mean()) for s, g in gap.items()}
    best = min(SCALES, key=lambda s: abs(means[s] - 0.1004))
    per_circuit = {n: round(float(np.mean([r[3] for r in rows if r[1] == n and r[2] == best])), 3)
                   for n in QBENCH_MIX}
    report = dict(reference=0.1004, mean_gap={str(k): round(v, 4) for k, v in means.items()},
                  chosen_cz_scale=best, per_circuit=per_circuit,
                  per_chip={c: round(float(np.mean([r[3] for r in rows if r[0] == c and r[2] == best])), 4)
                            for c in TUNING_CHIPS},
                  faults=asdict(replace(FaultModel(), cz_scale=best)))
    print(json.dumps(report, indent=1))
    Path("results/fault_calibration.json").write_text(json.dumps(report, indent=2))
