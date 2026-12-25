"""The Judge when the gain itself drifts around the one-point threshold it is tested against."""
import math

import numpy as np
import pytest

from shelflife.budget import ShotBudget
from shelflife.chip import DAILY, ChipHistory
from shelflife.judge import BETS, EProcess, judge
from shelflife.world import DriftingGainChip, FaultModel, Lab, Runnable

MIN_GAIN, ALPHA = 0.01, 0.10


def test_expected_evidence_is_at_most_one_when_drift_reacts_and_stopping_is_worst_case():
    """Exact: every outcome of 6 batches, with the true gain redrawn after each result."""
    rng = np.random.default_rng(0)

    def value(products, total, t):
        """Largest E[W(true average)] that any stopping rule can still reach from here."""
        now = float(np.mean(products / (1 + BETS * total / t) ** t)) if t else 0.0
        if t == 6:
            return now
        mu = rng.uniform(-0.9, 0.9)
        up, down = (value(products * (1 + BETS * d), total + mu, t + 1) for d in (1, -1))
        return max(now, (1 + mu) / 2 * up + (1 - mu) / 2 * down)

    assert max(value(np.ones(len(BETS)), 0.0, 0) for _ in range(200)) <= 1 + 1e-9


def test_average_at_the_threshold_gives_no_expected_evidence():
    drift = MIN_GAIN + np.linspace(-0.05, 0.05, 600)
    # feeding the true means gives the exact expected e-value; see test_judge.py
    assert EProcess().update(drift).log_e(MIN_GAIN) <= 1e-9
    assert EProcess().update(drift + 0.05).log_e(MIN_GAIN) > math.log(1 / ALPHA)


@pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")
def test_false_share_per_search_stays_below_the_limit_while_gains_drift():
    """The agent's own rule: 6 finalists, up to 4 days, stopping once all are approved."""
    chip = DriftingGainChip(ChipHistory("ibm_kingston"), FaultModel(), 1)
    old, start, searches = Runnable("old", None, frozenset()), 62, 400
    false, over, naive, approved = [], [], [], 0
    for s in range(searches):
        lab = Lab(chip, ShotBudget(10**7), s)
        claims = [Runnable(f"{s}/{i}", None, frozenset()) for i in range(6)]
        tests = [EProcess() for _ in claims]
        for w in range(4):
            for e, c in zip(tests, claims):
                e.update(lab.paired_batches(c, old, start + w, 326, 16, f"judge/{w}"))
            verdicts = judge(tests, len(claims), ALPHA, MIN_GAIN)
            if w >= 1 and all(v.approved for v in verdicts):
                break
        gain = np.array([[chip.true_success(c.key, None, None, d) - chip.true_success("old", None, None, d)
                          for d in range(start, start + w + 2)] for c in claims])
        truth = ((gain[:, 1:] + gain[:, :-1]) / 2).mean(1)
        ok = np.array([v.approved for v in verdicts])
        bound = np.array([v.lower_bound for v in verdicts])
        share = lambda bad, chosen: (bad & chosen).sum() / max(chosen.sum(), 1)
        false.append(share(truth <= MIN_GAIN, ok))
        over.append(share(bound > truth, ok))
        # control: trusting the gain measured on one day must fail badly in this world
        first = np.array([lab.paired_batches(c, old, start, 326, 16, "naive").mean() > MIN_GAIN for c in claims])
        naive.append(share(truth <= MIN_GAIN, first))
        approved += ok.sum()
    assert np.mean(false) <= ALPHA and np.mean(over) <= ALPHA
    assert np.mean(naive) > ALPHA  # the world is hard enough to catch a rule that ignores drift
    assert approved >= searches / 4  # and the Judge is not passing by refusing everything
    print(f"false {np.mean(false):.4f} overstated {np.mean(over):.4f} naive {np.mean(naive):.3f} approved {approved}")
