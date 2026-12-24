import math

import numpy as np
import pytest

from shelflife.expiry import forecast_days, lifetime
from shelflife.judge import EProcess, e_bh, judge


def paths(p_new, p_old, runs, rng, shots=16):
    """Final-time and running-max log e-values for many simulated tests at m = 0."""
    from shelflife.judge import BETS, LOG_WEIGHT
    from scipy.special import logsumexp
    a, b = rng.binomial(shots, p_new, (runs, len(p_new))), rng.binomial(shots, p_old, (runs, len(p_old)))
    d = (a - b) / shots
    s = np.stack([np.log1p(k * d).cumsum(1) for k in BETS])
    return logsumexp(LOG_WEIGHT + s, axis=0), d


def test_vectorised_and_class_versions_agree():
    rng = np.random.default_rng(0)
    w, d = paths(np.full(300, 0.72), np.full(300, 0.7), 1, rng)
    assert EProcess().update(d[0]).log_e(0.0) == pytest.approx(w[0, -1])
    split = EProcess().update(d[0][:120]).update(d[0][120:])
    assert split.log_e(0.01) == pytest.approx(EProcess().update(d[0]).log_e(0.01))


@pytest.mark.parametrize("name,delta", [
    ("no gain", np.zeros(600)),
    ("loss turning to gain, average never above zero", np.linspace(-0.05, 0.05, 600)),
    ("alternating loss and gain", np.where(np.arange(600) // 20 % 2, 0.05, -0.05)),
])
def test_peeking_at_every_batch_rarely_approves_a_non_gain(name, delta):
    """Validity at any stopping time, including under drift."""
    w, _ = paths(0.6 + delta, np.full(600, 0.6), 4000, np.random.default_rng(1))
    assert (w.max(1) >= math.log(10)).mean() <= 0.10
    # E[prod(1 + k D)] = prod(1 + k E[D]), so feeding the true means gives the exact
    # expected e-value. A Monte Carlo mean is useless here: single values exceed 100.
    assert EProcess().update(delta).log_e(0.0) <= 1e-9


def test_real_gain_is_found_and_not_overstated():
    rng, found, over = np.random.default_rng(2), 0, 0
    for _ in range(300):
        d = (rng.binomial(16, 0.75, 3000) - rng.binomial(16, 0.70, 3000)) / 16
        v = judge([EProcess().update(d)], tries=200, alpha=0.1, min_gain=0.01)[0]
        found += v.approved
        over += v.approved and v.lower_bound > 0.05
    assert found >= 295 and over / 300 <= 0.10


def test_more_tries_raise_the_bar():
    e = [math.log(100)]
    assert e_bh(e, 10, 0.1) == [0] and e_bh(e, 11, 0.1) == []
    assert e_bh([math.log(60), math.log(60), 0.0], 10, 0.1) == [0, 1]  # shared discovery
    with pytest.raises(ValueError):
        e_bh([1.0, 2.0], 1, 0.1)


def test_certified_bound_never_falls_below_tested_gain():
    rng = np.random.default_rng(3)
    ps = [EProcess().update((rng.binomial(16, 0.7 + g, 4000) - rng.binomial(16, 0.7, 4000)) / 16)
          for g in (0.0, 0.03, 0.06, 0.1)]
    vs = judge(ps, 50, 0.1, 0.01)
    assert any(v.approved for v in vs) and not vs[0].approved
    assert all(v.lower_bound >= 0.01 - 1e-6 for v in vs if v.approved)


@pytest.mark.parametrize("bad", [[1.2], [float("nan")], [-1.01]])
def test_rejects_impossible_data(bad):
    with pytest.raises(ValueError):
        EProcess().update(bad)


def test_expiry_needs_nine_past_claims_and_is_careful():
    assert forecast_days([5] * 8) is None
    assert forecast_days([5, 9, 7, 3, 8, 14, 10, 6, 12]) == 3
    assert forecast_days([100] * 30) == 14
    rng, ok = np.random.default_rng(4), []
    for _ in range(4000):
        t = rng.geometric(0.05, 31)
        ok.append(t[-1] >= forecast_days(t[:-1]))
    assert np.mean(ok) >= 0.89


def test_lifetime_counts_whole_good_days():
    assert lifetime([0.05, 0.04, 0.03, 0.01, 0.05], 0.02) == 2
    assert lifetime([0.05] * 15, 0.02) == 14
    assert lifetime([0.01, 0.05], 0.02) == 0
