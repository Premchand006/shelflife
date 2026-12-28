"""Follow every certificate from a fixed set of searches for 27 days.

Nothing is hand-picked: all certificates issued by these searches appear on the dashboard.
The output goes to runs/demo.json. The published copy, results/demo.json, is never overwritten.
"""
import json
from concurrent.futures import ProcessPoolExecutor, as_completed

from common import grid, history
from shelflife import MAX_WORKERS
from shelflife.budget import ShotBudget
from shelflife.chip import ROOT, TUNING_CHIPS
from shelflife.evaluate import true_gains
from shelflife.pipeline import Agent
from shelflife.shelf import issue
from shelflife.watch import step
from shelflife.world import Lab

FOLLOW = 27  # the 13-renewal cap falls on day 28
NAMES = {"ghz": "GHZ", "bv": "Bernstein-Vazirani", "qft": "QFT round trip"}


def one(s):
    agent = Agent(s, history(s.chip))
    state = agent.run()
    out = []
    approved = [i for i, v in zip(state["finalists"], state["verdicts"]) if v["approved"]]
    lab = Lab(agent._chip, ShotBudget(10**8), s.seed)
    for cert in issue(agent, state):
        item = next(state["shortlist"][i] for i in approved if cert.candidate_qasm ==
                    agent.qasm(agent._version(state["shortlist"][i])))
        new, old = agent.runnable(agent._version(item)), agent.runnable(agent.baseline)
        life = cert.expires_day - cert.issued_day
        for d in range(cert.issued_day + 1, cert.issued_day + FOLLOW + 1):
            # by day d the owner has seen everything published up to day d
            step(cert, d, lab, new, old, agent.history.snapshot(d), life)
        kind, n = s.task.split("-")
        truth = true_gains(agent, item, range(cert.issued_day, cert.issued_day + FOLLOW + 1))
        out.append(dict(cert.to_dict(), task_name=f"{NAMES[kind]} ({n} qubits)", shelf_life=life,
                        truth=[round(float(x), 5) for x in truth]))
    return out


if __name__ == "__main__":
    jobs = [s for s in grid(TUNING_CHIPS, 21, seed0=30000) if s.day <= 316 - 6 - FOLLOW - 3]
    print(f"Running {len(jobs)} searches. This takes a few minutes.", flush=True)
    parts = {}
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        waiting = {ex.submit(one, s): i for i, s in enumerate(jobs)}
        for done in as_completed(waiting):
            i = waiting[done]
            parts[i] = done.result()
            print(f"  {len(parts)}/{len(jobs)}  {jobs[i].task} on {jobs[i].chip}, day {jobs[i].day}: "
                  f"{len(parts[i])} certificates", flush=True)
    certs = [c for i in sorted(parts) for c in parts[i]]
    out = ROOT / "runs" / "demo.json"
    out.parent.mkdir(exist_ok=True)
    text = json.dumps(certs, indent=1)
    out.write_text(text, encoding="utf-8")
    print(f"{len(jobs)} searches issued {len(certs)} certificates. Saved to runs/demo.json.")
    same = json.loads((ROOT / "results" / "demo.json").read_text(encoding="utf-8")) == json.loads(text)
    print("They match the published copy." if same else "They differ from the published copy in results/demo.json.")
