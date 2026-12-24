"""Scoring with the hidden truth. Nothing in the agent imports this module."""

from __future__ import annotations

import numpy as np

from .budget import ShotBudget
from .expiry import CAP_DAYS, lifetime
from .pipeline import Agent, State
from .world import Lab


def true_gains(agent: Agent, item: dict, days) -> np.ndarray:
    chip = agent._chip
    new, old = agent.runnable(agent._version(item)), agent.runnable(agent.baseline)
    f = lambda r, d: chip.true_success(r.key, r.circuit, r.correct, d)
    return np.array([f(new, d) - f(old, d) for d in days])


def recheck_passes(agent: Agent, item: dict, k: int = 3) -> list[bool]:
    """Simple rechecking: does the claim still win on each later day's published data?"""
    from .noise import success_probability
    from .world import published_spec
    out = []
    for d in range(1, k + 1):
        spec = published_spec(agent.history.snapshot(agent.s.day + d))
        a, b = (success_probability(agent.compiled(v), agent.correct, spec)
                for v in (agent._version(item), agent.baseline))
        out.append(bool(a > b))
    return out


def shot_recheck(agent: Agent, item: dict, claims: int, days: int = 3) -> list[float]:
    """The tougher rival: spend the whole budget on daily A/B retests of every claim.

    Returns each day's measured gain; it approves claims that win on all days.
    """
    s = agent.s
    lab = Lab(agent._chip, ShotBudget(s.budget), s.seed)
    batches = s.budget // (2 * s.batch_shots * claims * days)
    new, old = agent.runnable(agent._version(item)), agent.runnable(agent.baseline)
    return [round(float(lab.paired_batches(new, old, s.judge_day + d, batches, s.batch_shots,
                                           f"recheck/{d}").mean()), 5) for d in range(days)]


def evaluate(agent: Agent, state: State) -> list[dict]:
    """One row per shortlisted claim: what was decided, and what was true."""
    s, rows = agent.s, []
    start, issue = s.judge_day, state["issue_day"]
    verdict = {i: v for i, v in zip(state["finalists"], state["verdicts"])}
    for i, item in enumerate(state["shortlist"]):
        g = true_gains(agent, item, range(start, issue + 1))
        # batches move linearly between days, so the window average is the trapezoid mean
        average = lambda g: float(np.mean((g[1:] + g[:-1]) / 2)) if len(g) > 1 else float(g[0])
        window = average(g)
        rival = average(true_gains(agent, item, range(start, start + 4)))  # its own 3 test days
        v = verdict.get(i)
        approved = bool(v and v["approved"])
        row = dict(chip=s.chip, task=s.task, day=s.day, seed=s.seed, source=s.source,
                   skeptic=s.skeptic, budget=s.budget, count=s.count_tries, claim=i, tries=len(state["versions"]),
                   twin_gain=item["gain"], published_gain=item["scores"]["published"]
                   - item["baseline_scores"]["published"],
                   true_window_gain=window, true_issue_gain=float(g[-1]),
                   rival_window_gain=rival, rival_real=rival > s.min_gain,
                   real=window > s.min_gain, finalist=v is not None, approved=approved,
                   lower_bound=v["lower_bound"] if v else None,
                   measured=v["mean_gain"] if v else None, issue_day=issue,
                   recheck=recheck_passes(agent, item),
                   shot_recheck=shot_recheck(agent, item, len(state["shortlist"])))
        if approved:
            promise = agent.promise(v)
            follow = true_gains(agent, item, range(issue, issue + CAP_DAYS + 1))
            row |= dict(promise=promise, overstated=bool(v["lower_bound"] > window),
                        lifetime=lifetime(follow, promise), follow=[round(float(x), 5) for x in follow])
        rows.append(row)
    return rows
