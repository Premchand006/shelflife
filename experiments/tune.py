"""Everything measured on the two tuning chips. ibm_fez is never opened here.

usage: tune.py compare|null|known [runs per chip]
"""
import json
import sys
from pathlib import Path

from common import grid, run_jobs, summary
from shelflife.chip import TUNING_CHIPS

COMPARE = {
    "greedy": {}, "random": dict(skeptic="random"), "none": dict(skeptic="none", entry_bar=-1.0),
    "judged_only": dict(count_tries="judged"),
    "greedy_100k": dict(budget=100_000), "greedy_60k": dict(budget=60_000, skeptic_tests=12),
    "judged_60k": dict(budget=60_000, skeptic_tests=12, count_tries="judged"),
}
CHECK = {"greedy": {}, "forced": dict(skeptic="none", entry_bar=-1.0, finalists=10),
         "forced_judged_only": dict(skeptic="none", entry_bar=-1.0, finalists=10, count_tries="judged")}

if __name__ == "__main__":
    mode, n = sys.argv[1], int(sys.argv[2])
    seed0 = {"compare": 1000, "null": 5000, "known": 7000}[mode]
    variants = COMPARE if mode == "compare" else CHECK
    world = None if mode == "compare" else mode
    merged = run_jobs([(s, variants, world) for s in grid(TUNING_CHIPS, n, seed0=seed0)])
    Path("runs").mkdir(exist_ok=True)
    Path(f"runs/{mode}.json").write_text(json.dumps(merged))
    for name, rows in merged.items():
        s = summary(rows)
        if mode == "null":
            runs = {(r["chip"], r["seed"]) for r in rows}
            hit = {(r["chip"], r["seed"]) for r in rows if r["approved"]}
            lucky = {(r["chip"], r["seed"]) for r in rows if all(g > 0.01 for g in r["shot_recheck"])}
            print(name, "runs", len(runs), "issued any", len(hit), "shot-recheck issued any", len(lucky))
        else:
            life = s.pop("lifetimes")
            print(name, json.dumps(s), "median life", life[len(life) // 2] if life else None)
