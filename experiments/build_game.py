"""Make docs/play/cases.json: real decisions from the tuning chips, for people to judge.

Only cases whose true gain is above half a point either way are used, half helped and half hurt,
so scores in the game are not real-world rates.
"""
import json
import random
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta

import numpy as np

from decide_test import TUNING, true_spec
from shelflife import MAX_WORKERS
from shelflife.chip import FIRST_DAY, ROOT, TUNING_CHIPS, ChipHistory
from shelflife.circuits import Version, benchmark, compile_version, target_for
from shelflife.decide import WINDOW, decide, rates, score
from shelflife.noise import success_probability

OUT = ROOT / "docs" / "play" / "cases.json"
CLEAR, EACH = 0.005, 60
NAMES = {"ghz": "GHZ", "bv": "Bernstein-Vazirani", "qft": "QFT round trip", "grover": "Grover search"}


def worst_part(c, r):
    """The part of the chip that costs this circuit most on one day's rates, in plain words."""
    loss = {}
    for i in c.data:
        q = tuple(sorted(c.find_bit(x).index for x in i.qubits))
        name = i.operation.name
        if name in ("rz", "barrier"):
            continue
        e = r["cz"].get(q, 0.5) if name == "cz" else r["ro" if name == "measure" else "sx"][q[0]]
        text = (f"the link between qubits {q[0]} and {q[1]}" if name == "cz" else
                f"reading out qubit {q[0]}" if name == "measure" else f"gates on qubit {q[0]}")
        total, rate, n = loss.get(text, (0, 0, 0))
        loss[text] = total + np.log1p(-min(e, 0.999)), e, n + 1
    text, (_, rate, n) = min(loss.items(), key=lambda x: x[1][0])
    times = "once" if n == 1 else f"{n} times"
    return f"{text}, used {times} at {100 * rate:.1f}% error" if rate < 0.5 else f"{text}, which was reported as broken"


def case(row):
    h, task, day = ChipHistory(row["chip"]), row["circuit"], row["day"]
    old, new = (compile_version(task, Version(None, 3, 0), target_for(h.snapshot(d))) for d in (day - row["age"], day))
    daily = lambda c: [round(100 * score(c, rates(h, d)), 1) for d in range(day - WINDOW + 1, day + 1)]
    recent, spec = rates(h, day, WINDOW), true_spec(h, day + 1)
    truth = [success_probability(c, benchmark(task)[1], spec) for c in (old, new)]
    kind, n = task.split("-")
    helped = truth[1] > truth[0]
    return dict(chip=row["chip"], date=str(FIRST_DAY + timedelta(days=day)), circuit=f"{NAMES[kind]}, {n} qubits",
                age=row["age"], old=daily(old), new=daily(new), truth=[round(100 * x, 1) for x in truth],
                gain=round(100 * (truth[1] - truth[0]), 1), rule=decide(score(new, recent) - score(old, recent)),
                why=f"The biggest loss in the {'old' if helped else 'new'} circuit was "
                    f"{worst_part(old if helped else new, rates(h, day + 1))}.")


if __name__ == "__main__":
    saved = json.loads(TUNING.read_text(encoding="utf-8"))
    rows = [dict(zip(saved["row_columns"], r)) for r in saved["rows"]]
    rng, seen, chosen = random.Random(0), set(), {True: [], False: []}
    rng.shuffle(rows)
    for r in rows:
        key, side = (r["chip"], r["circuit"], r["day"]), r["true"] > 0
        # a slightly higher bar, so that no case falls below it after rounding or on another computer
        if abs(r["true"]) > CLEAR + 0.001 and key not in seen and len(chosen[side]) < EACH:
            seen.add(key)
            chosen[side].append(r)
    picked = chosen[True] + chosen[False]
    rng.shuffle(picked)
    assert {r["chip"] for r in picked} == set(TUNING_CHIPS)
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        cases = list(ex.map(case, picked))
    assert all(abs(c["gain"]) > 100 * CLEAR and abs(c["gain"] / 100 - r["true"]) < 0.001 and c["rule"] == r["answer"]
               for c, r in zip(cases, picked))
    OUT.write_text("[\n" + ",\n".join(json.dumps(c) for c in cases) + "\n]\n", encoding="utf-8", newline="\n")
    right = sum((c["rule"] == "RECOMPILE") == (c["gain"] > 0) for c in cases)
    print(f"{len(cases)} cases, {OUT.stat().st_size // 1024} KB. The rule is right in {right}.")
