"""Follow every certificate from a fixed set of searches for 27 days.

Nothing is hand-picked: all certificates issued by these searches appear on the dashboard.
"""
import json
from concurrent.futures import ProcessPoolExecutor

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
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        certs = [c for part in ex.map(one, jobs) for c in part]
    (ROOT / "results" / "demo.json").write_text(json.dumps(certs, indent=1))
    print(f"{len(jobs)} searches issued {len(certs)} certificates:")
    for status in ("active", "expired", "cancelled"):
        print(f"  {status}: {sum(c['status'] == status for c in certs)}")
    print("Open them with: uv run shelflife dashboard")
