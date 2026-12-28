"""Does the keep-or-recompile rule help? Replayed from real IBM calibration data.

    decide_test.py           the two tuning chips -> results/decide_tuning.json
    decide_test.py --lock    write the plan and pass mark -> results/decide_locked.json
    decide_test.py --final   once, on ibm_fez -> results/decide_final.json, pass or fail

On each test day a circuit compiled that day is compared with the same circuit compiled 7, 14
and 28 days earlier. The true gain is the difference in simulated success on the rates
published the NEXT day. No policy except "perfect" sees that day.

Published numbers come from Linux. On Windows the compiler picks a different circuit in a few
cases, which moves some numbers by up to about 0.3.
"""
import json
import platform
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from shelflife import MAX_WORKERS
from shelflife.chip import ROOT, SEALED_CHIP, TUNING_CHIPS, ChipHistory
from shelflife.circuits import (QBENCH_MIX, CompileError, Version, benchmark, check_same_job,
                                compile_version, target_for)
from shelflife.decide import MARGIN, WINDOW, decide, rates, score
from shelflife.noise import NoiseSpec, success_probability

RES = ROOT / "results"
TUNING, LOCKED, FINAL = (RES / f"decide_{n}.json" for n in ("tuning", "locked", "final"))
TAG = "decide-locked"
GUARDED = ["src/shelflife/decide.py", "experiments/decide_test.py", "results/decide_locked.json"]
AGES, BIG = (7, 14, 28), 0.01  # days; one percentage point
POLICIES = {"always": "Always recompile", "never": "Never recompile",
            "today": "Recompile if today's data says so", "random": "Random, as often as this rule",
            "rule": "This rule", "perfect": "Perfect choice"}
DRAWS, BLOCK = 2000, 28  # random-policy and bootstrap draws; days per bootstrap block


def days_to_test(n_days):
    return range(20, n_days - 7, 7)


def true_spec(h, day):
    """The rates published on `day`, for scoring. Failed parts count as 0.5, a missing sx as 0.01."""
    fill = lambda a, x: np.where(np.isfinite(a[day]), a[day], x)
    return NoiseSpec(fill(h.sx, 0.01), fill(h.p01, 0.5), fill(h.p10, 0.5),
                     dict(zip(map(tuple, h.edges.tolist()), fill(h.cz, 0.5))))


def rows_for(job):
    """Every decision for one circuit on one chip, plus what went wrong while compiling."""
    chip, task = job
    h, compiled, unproven, crashed = ChipHistory(chip, unseal=chip == SEALED_CHIP), {}, 0, 0
    correct, days = benchmark(task)[1], days_to_test(h.n_days)
    for d in days:
        try:
            compiled[d] = compile_version(task, Version(None, 3, 0), target_for(h.snapshot(d)))
            unproven += not check_same_job(task, compiled[d])[0]
        except CompileError:
            crashed += 1
    rows = []
    for d in days:
        pairs = [(age, compiled[d - age]) for age in AGES if d in compiled and d - age in compiled]
        if not pairs:
            continue
        truth, today, past = true_spec(h, d + 1), rates(h, d), rates(h, d, WINDOW)
        measure = lambda c: (success_probability(c, correct, truth), score(c, today), score(c, past))
        new = measure(compiled[d])
        for age, old in pairs:
            true, now, history = (n - o for n, o in zip(new, measure(old)))
            rows.append(dict(chip=chip, circuit=task, day=d, age=age, true=round(true, 6),
                             today=round(now, 6), history=round(history, 6), answer=decide(history)))
    return rows, dict(compiled=len(compiled), unproven=unproven, compiler_crashes=crashed)


def table(rows, seed=0):
    """Each policy's share of recompiles, helped and hurt, and its average gain, all in percent
    or points, with 95% ranges from a bootstrap over 4-week blocks of days within each chip."""
    rng = np.random.default_rng(seed)
    true = np.array([r["true"] for r in rows])
    picks = {"always": np.ones(len(rows)), "never": np.zeros(len(rows)),
             "today": np.array([r["today"] > 0 for r in rows], float),
             "rule": np.array([r["answer"] == "RECOMPILE" for r in rows], float),
             "perfect": (true > 0).astype(float)}
    p = picks["rule"].mean()
    picks["random"] = np.mean([rng.random(len(rows)) < p for _ in range(DRAWS)], axis=0)
    # one line per row: for each policy, recompiles, helped, hurt and gain
    each = np.array([[picks[k], picks[k] * (true > BIG), picks[k] * (true < -BIG), picks[k] * true]
                     for k in POLICIES])
    labels = [(r["chip"], (r["day"] - 20) // BLOCK) for r in rows]
    draws = np.zeros((DRAWS, *each.shape[:2]))
    size = np.zeros(DRAWS)
    for chip in sorted({c for c, _ in labels}):
        blocks = [np.array([x == b for x in labels]) for b in sorted({x for x in labels if x[0] == chip})]
        sums = np.array([each[:, :, b].sum(axis=2) for b in blocks])
        counts = np.array([b.sum() for b in blocks])
        pick = rng.integers(len(blocks), size=(DRAWS, len(blocks)))
        draws += sums[pick].sum(axis=1)
        size += counts[pick].sum(axis=1)
    draws = 100 * draws / size[:, None, None]
    mean = 100 * each.mean(axis=2)
    ci = lambda x: [round(float(v), 2) for v in np.quantile(x, [.025, .975])]
    names = ("recompiles", "helped", "hurt", "average_gain")
    out = {k: {n: dict(value=round(float(mean[i, j]), 2), ci95=ci(draws[:, i, j])) for j, n in enumerate(names)}
           for i, k in enumerate(POLICIES)}
    a, r = list(POLICIES).index("always"), list(POLICIES).index("rule")
    return dict(decisions=len(rows), policies=out, rule_minus_always=dict(
        average_gain=dict(value=round(float(mean[r, 3] - mean[a, 3]), 2), ci95=ci(draws[:, r, 3] - draws[:, a, 3])),
        hurt=dict(value=round(float(mean[r, 2] - mean[a, 2]), 2), ci95=ci(draws[:, r, 2] - draws[:, a, 2]))))


def study(chips):
    jobs = [(chip, task) for chip in chips for task in QBENCH_MIX]
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        parts = list(ex.map(rows_for, jobs))
    rows = [r for part, _ in parts for r in part]
    tables = {}
    for age in AGES:
        some = [r for r in rows if r["age"] == age]
        tables[str(age)] = dict(
            all=table(some),
            by_chip={c: table([r for r in some if r["chip"] == c]) for c in chips},
            by_circuit={t: table([r for r in some if r["circuit"] == t]) for t in QBENCH_MIX})
    columns = ("chip", "circuit", "day", "age", "true", "today", "history", "answer")
    return dict(
        note="Replayed from real IBM calibration data. Nothing here ran on a quantum computer.",
        units="recompiles, helped and hurt are percentages of decisions; average_gain is in percentage points",
        platform=platform.system(), chips=list(chips), policies=POLICIES, circuits=list(QBENCH_MIX), ages=list(AGES),
        compiling={k: sum(p[k] for _, p in parts) for k in ("compiled", "unproven", "compiler_crashes")},
        tables=tables, row_columns=columns, rows=[[r[c] for c in columns] for r in rows])


def verdict(result, locked):
    """Apply the locked pass mark to the raw rows, not to the rounded tables."""
    mark = locked["pass_mark"]
    at = {c: i for i, c in enumerate(result["row_columns"])}
    rows = [r for r in result["rows"] if r[at["age"]] == mark["age"]]
    true = np.array([r[at["true"]] for r in rows])
    rule = np.array([r[at["answer"]] == "RECOMPILE" for r in rows])
    hurt_always, hurt_rule = 100 * (true < -BIG).mean(), 100 * (rule & (true < -BIG)).mean()
    gain_always, gain_rule = 100 * true.mean(), 100 * (rule * true).mean()
    a = bool(hurt_rule <= mark["hurt_at_most_this_share_of_always"] * hurt_always)
    b = bool(gain_rule >= gain_always - mark["average_gain_at_most_points_below_always"])
    return dict(passed=a and b, hurts_at_most_half_as_often=a, gain_close_enough=b,
                hurt_rule=round(hurt_rule, 3), hurt_always=round(hurt_always, 3),
                gain_rule=round(gain_rule, 3), gain_always=round(gain_always, 3))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def lock_problem():
    """Why the lock does not hold, or None."""
    if git("rev-parse", "--verify", f"refs/tags/{TAG}").returncode:
        return f"the tag `{TAG}` does not exist"
    if git("diff", "--quiet", TAG, "--", *GUARDED).returncode:
        return f"a locked file changed since the tag `{TAG}`"
    return None


def save(path, data):
    """Indented tables, but one line per row of raw data."""
    rows = data.pop("rows", None)
    text = json.dumps(data, indent=1)
    if rows is not None:
        text = text[:-2] + ',\n "rows": [\n' + ",\n".join(json.dumps(r) for r in rows) + "\n ]\n}"
    path.write_text(text + "\n", encoding="utf-8")


def show(result):
    for age in result["ages"]:
        t = result["tables"][str(age)]["all"]
        print(f"\nCircuits {age} days old, {t['decisions']} decisions")
        for k, name in result["policies"].items():
            v = t["policies"][k]
            print(f"  {name:<34}" + "".join(f"{v[n]['value']:>8.2f}" for n in v))
        d = t["rule_minus_always"]["average_gain"]
        print(f"  rule minus always, average gain: {d['value']:+.2f} ({d['ci95'][0]:+.2f} to {d['ci95'][1]:+.2f})")
    print("Compiling:", result["compiling"])


def lock():
    if git("rev-parse", "--verify", f"refs/tags/{TAG}").returncode == 0:
        raise SystemExit(f"The tag `{TAG}` exists, so the plan is fixed.")
    save(LOCKED, dict(
        question="Can recent chip history tell you when recompiling will help, and when it will hurt?",
        chip=SEALED_CHIP, platform="Linux", circuits=list(QBENCH_MIX), ages=list(AGES), test_days="range(20, n_days - 7, 7)",
        rule=dict(window_days=WINDOW, margin=MARGIN, code="src/shelflife/decide.py",
                  text="Score both circuits on the median of the last 14 days. KEEP if the gain is zero or less, "
                       "RECOMPILE if it is above 0.005, otherwise NOT SURE. NOT SURE counts as keep."),
        measures=dict(
            true_gain="simulated success of the new circuit minus the old one, on the rates published the next day",
            recompiles="share of decisions where the policy recompiles",
            helped="share of all decisions where the policy recompiles and the true gain is above 0.01",
            hurt="share of all decisions where the policy recompiles and the true gain is below -0.01",
            average_gain="mean true gain over all decisions, counting 0 when the policy keeps",
            intervals="bootstrap over 4-week blocks of days within each chip"),
        pass_mark=dict(age=14, hurt_at_most_this_share_of_always=0.5,
                       average_gain_at_most_points_below_always=0.25,
                       text="For circuits 14 days old on ibm_fez, the rule must (a) hurt at most half as often as "
                            "always recompiling and (b) have an average gain no more than 0.25 points below it."),
        limits=["ibm_fez was already used for v1's final test and in earlier project tests, so it is not a fully "
                "unseen chip.",
                "The strongest test will be data published after this lock."]))
    print("Wrote", LOCKED.relative_to(ROOT))


def final():
    if FINAL.exists():
        raise SystemExit("The final run has already been done. It is never repeated.")
    if problem := lock_problem():
        raise SystemExit(f"Refusing to open {SEALED_CHIP}: {problem}.")
    locked = json.loads(LOCKED.read_text(encoding="utf-8"))
    if platform.system() != locked["platform"]:
        raise SystemExit(f"The plan says to run this on {locked['platform']}.")
    result = study([SEALED_CHIP])
    save(FINAL, dict(verdict=verdict(result, locked), pass_mark=locked["pass_mark"]["text"],
                     limits=locked["limits"], commit=git("rev-parse", "HEAD").stdout.strip(), **result))


if __name__ == "__main__":
    if "--lock" in sys.argv:
        lock()
    elif "--final" in sys.argv:
        final()
        done = json.loads(FINAL.read_text(encoding="utf-8"))
        show(done)
        print("\nPass mark:", "PASS" if done["verdict"]["passed"] else "FAIL", done["verdict"])
    else:
        result = study(TUNING_CHIPS)
        show(result)
        save(TUNING, result)
