"""Small LLM arm: the same searches with Claude, evolution, and random proposals.

Replies are saved, so a rerun makes no calls. usage: llm_arm.py [--offline] [searches]
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common import grid
from shelflife.chip import TUNING_CHIPS
from shelflife.evaluate import evaluate
from shelflife.llm import Claude, LLMError
from shelflife.pipeline import Agent
from dataclasses import replace


def one(job):
    s, offline = job
    out = {}
    for source, sk in (("llm", "llm"), ("evolution", "greedy"), ("random", "greedy")):
        a = Agent(replace(s, source=source, skeptic=sk), llm=Claude(offline=offline))
        try:
            st = a.run()
        except LLMError as exc:
            return dict(task=s.task, chip=s.chip, day=s.day, error=str(exc)[:200])
        rows = evaluate(a, st)
        out[source] = dict(best_true=max(r["true_window_gain"] for r in rows),
                           real=sum(r["real"] for r in rows), approved=sum(r["approved"] for r in rows),
                           false=sum(r["approved"] and not r["real"] for r in rows),
                           ideas={k: v for k, v in st["ideas"].items() if k != "refused"},
                           refused=st["ideas"].get("refused", []))
    return dict(task=s.task, chip=s.chip, day=s.day, seed=s.seed, **out)


if __name__ == "__main__":
    offline = "--offline" in sys.argv
    n = int(next((a for a in sys.argv[1:] if a.isdigit()), 6))
    jobs = [(s, offline) for s in grid(TUNING_CHIPS, n // 2, seed0=9000)]
    with ThreadPoolExecutor(3) as ex:
        rows = list(ex.map(one, jobs))
    good = [r for r in rows if "error" not in r]
    offered = sum(r["llm"]["ideas"]["offered"] for r in good)
    report = dict(searches=len(good), failed=[r for r in rows if "error" in r],
                  idea_validity=round(sum(r["llm"]["ideas"]["valid"] for r in good) / max(offered, 1), 3),
                  ideas_offered=offered,
                  mean_best_true_gain={k: round(float(np.mean([r[k]["best_true"] for r in good])), 4)
                                       for k in ("llm", "evolution", "random")},
                  approved={k: sum(r[k]["approved"] for r in good) for k in ("llm", "evolution", "random")},
                  rows=rows)
    Path("results/llm_arm.json").write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))
