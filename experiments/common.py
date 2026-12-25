"""Run many independent agents in parallel and summarise them."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from shelflife import MAX_WORKERS
from shelflife.chip import ChipHistory
from shelflife.circuits import TASKS, CompileError
from shelflife.evaluate import evaluate
from shelflife.pipeline import Agent, Settings

_HIST = {}


def history(chip, unseal=False):
    if chip not in _HIST:
        _HIST[chip] = ChipHistory(chip, unseal=unseal)
    return _HIST[chip]


def run_one(s: Settings):
    from shelflife.llm import Claude
    llm = Claude(offline=True) if "llm" in (s.source, s.skeptic) else None
    agent = Agent(s, history(s.chip, s.unseal), llm=llm)
    state = agent.run()
    return evaluate(agent, state)


def run_variants(job):
    """One search, then several ways of testing its shortlist (paired comparison)."""
    s, variants, world = job
    from shelflife.world import FaultModel, KnownGainChip, NoGainChip
    h, out = history(s.chip, s.unseal), {}
    chip = {"null": NoGainChip, "known": KnownGainChip}[world](h, FaultModel(), s.seed) if world else None
    try:
        first = Agent(s, h, chip=chip)
    except CompileError as exc:
        print(f"skipped {s.task} day {s.day} seed {s.seed}: {exc}", flush=True)
        return {}
    state = first.plan({})
    while first.next_step(state) in ("explore", "shortlist"):
        state = {**state, **getattr(first, first.next_step(state))(state)}
    if world == "known":
        # plant a real 4-point gain in half of the shortlist
        chip.gain = 0.04
        chip.planted = frozenset(first.runnable(first._version(x)).key for x in state["shortlist"][::2])
    for name, kw in variants.items():
        a = first
        a.s = replace(s, **kw)
        plan = {**state["plan"], "finalists": a.s.finalists, "skeptic_tests": a.s.skeptic_tests}
        out[name] = [dict(r, variant=name) for r in evaluate(a, a.run({**state, "plan": plan}))]
    return out


def run_jobs(jobs):
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        merged = {}
        for part in ex.map(run_variants, jobs):
            for name, rows in part.items():
                merged.setdefault(name, []).extend(rows)
        return merged


def grid(chips, runs_per_chip, seed0=0, **kw) -> list[Settings]:
    """Days are spread evenly over history. More runs means closer starts: 1 to 3 days
    apart in the final run, so nearby searches share the same chip weather."""
    out = []
    for c in chips:
        days = np.linspace(14, 316 - 26, runs_per_chip).astype(int)
        for k, d in enumerate(days):
            out.append(Settings(chip=c, day=int(d), seed=seed0 + k, task=TASKS[k % len(TASKS)], **kw))
    return out


def run_all(settings):
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        return [r for rows in ex.map(run_one, settings) for r in rows]


def rate(num, den):
    return None if den == 0 else round(float(num) / float(den), 3)


def table(ok, real):
    ok = np.array(ok)
    return dict(approved=int(ok.sum()), false_rate=rate((ok & ~real).sum(), ok.sum()),
                real_kept=rate((ok & real).sum(), real.sum()))


def summary(rows, recheck_days=3):
    real = np.array([r["real"] for r in rows])
    ok = np.array([r["approved"] for r in rows])
    # simple rechecking approves claims that win today and on the next k days' data
    rival = np.array([r["rival_real"] for r in rows])
    re = np.array([r["published_gain"] > 0 and all(r["recheck"][:recheck_days]) for r in rows])
    looks = np.array([r["published_gain"] > 0 for r in rows])
    cert = [r for r in rows if r["approved"]]
    return dict(claims=len(rows), real=int(real.sum()),
                shelflife=dict(approved=int(ok.sum()), false_rate=rate((ok & ~real).sum(), ok.sum()),
                               real_kept=rate((ok & real).sum(), real.sum())),
                recheck=dict(approved=int(re.sum()), false_rate=rate((re & ~real).sum(), re.sum()),
                             real_kept=rate((re & real).sum(), real.sum())),
                shot_recheck=table([all(g > 0 for g in r["shot_recheck"]) for r in rows], rival),
                shot_recheck_min_gain=table([all(g > 0.01 for g in r["shot_recheck"]) for r in rows], rival),
                no_check=dict(approved=int(looks.sum()), false_rate=rate((looks & ~real).sum(), looks.sum())),
                overstated=rate(sum(r["overstated"] for r in cert), len(cert)),
                lifetimes=sorted(r["lifetime"] for r in cert))


if __name__ == "__main__":
    n, source, sk = int(sys.argv[1]), sys.argv[2], sys.argv[3]
    from shelflife.chip import TUNING_CHIPS
    rows = run_all(grid(TUNING_CHIPS, n, source=source, skeptic=sk))
    Path("runs").mkdir(exist_ok=True)
    Path(f"runs/tune_{source}_{sk}.json").write_text(json.dumps(rows))
    print(source, sk, json.dumps(summary(rows)))
