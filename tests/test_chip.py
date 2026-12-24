import copy

import numpy as np
import pytest

from shelflife.chip import (DAILY, ChipHistory, FutureDataError, Replay, SealedChipError)

pytestmark = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


@pytest.fixture(scope="module")
def kingston():
    return ChipHistory("ibm_kingston")


def test_agent_view_refuses_the_future(kingston):
    r = Replay(kingston, 50)
    r.published(50), r.published(0)
    with pytest.raises(FutureDataError):
        r.published(51)
    r.advance()
    assert r.published(51).day == 51
    with pytest.raises(ValueError):
        r.advance(-1)


def test_changing_the_future_changes_nothing_the_agent_sees(kingston):
    """Leak test: scramble every later day and compare the full agent view."""
    altered = copy.deepcopy(kingston)
    rng = np.random.default_rng(0)
    for name in ("t1", "t2", "sx", "p01", "p10", "cz"):
        arr = getattr(altered, name)
        arr[101:] = rng.random(arr[101:].shape)
    a, b = Replay(kingston, 100), Replay(altered, 100)
    for d in (0, 57, 100):
        x, y = a.published(d), b.published(d)
        for name in ("t1", "t2", "sx", "p01", "p10", "cz"):
            np.testing.assert_array_equal(getattr(x, name), getattr(y, name))


def test_units_and_failures_are_cleaned(kingston):
    assert len(kingston.edges) == 176 and kingston.n_qubits == 156
    t1 = kingston.t1[np.isfinite(kingston.t1)]
    assert t1.min() >= 0.5 and 100 < np.median(t1) < 600  # microseconds, not seconds
    cz = kingston.cz[np.isfinite(kingston.cz)]
    assert cz.max() < 0.999 and 0.0005 < np.median(cz) < 0.01


def test_the_unseen_chip_stays_sealed():
    with pytest.raises(SealedChipError):
        ChipHistory("ibm_fez")
