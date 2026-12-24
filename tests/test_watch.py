import numpy as np
import pytest

from shelflife.budget import ShotBudget
from shelflife.certificate import Certificate, Status
from shelflife.chip import DAILY, ChipHistory
from shelflife.watch import step
from shelflife.world import FaultModel, KnownGainChip, Lab, Runnable

pytestmark = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


class Fading(KnownGainChip):
    """The gain is 5 points until day 104, then minus 5."""

    def true_success(self, key, circuit, correct, day):
        return 0.6 + (0.05 if day <= 104 else -0.05) * (key == "new")


def follow(chip_class, days=25, seed=0):
    h = ChipHistory("ibm_kingston")
    chip = chip_class(h, FaultModel(), 1)
    chip.gain, chip.planted = 0.05, frozenset({"new"})
    cert = Certificate("ibm_kingston", "2026-05-01", "", "cz q[0],q[1];", (2, 3), (0, 1), "equivalent",
                       0.03, 0.02, 0.9, 200, 100, 106)
    lab = Lab(chip, ShotBudget(10**7), seed)
    new, old = Runnable("new", None, frozenset()), Runnable("old", None, frozenset())
    snap = h.snapshot(60)
    for d in range(101, 101 + days):
        step(cert, d, lab, new, old, snap, 6)
    return cert


def test_lasting_gain_is_renewed_and_lost_gain_is_cancelled():
    kept, lost = follow(KnownGainChip), follow(Fading)
    assert [e.kind for e in kept.events].count("renewed") >= 2
    assert lost.status is Status.CANCELLED
    # day 104 runs while the chip moves towards day 105, so the loss already shows
    assert lost.events[-1].day in (104, 105) and "retest failed" in lost.events[-1].reason
    assert all(e.reason for c in (kept, lost) for e in c.events)


def test_failed_hardware_cancels_without_spending_shots():
    h = ChipHistory("ibm_kingston")
    d = next(d for d in range(h.n_days) if (~h.snapshot(d).edge_ok).any())
    snap = h.snapshot(d)
    a, b = map(int, snap.edges[np.flatnonzero(~snap.edge_ok)[0]])
    cert = Certificate("ibm_kingston", "x", "", f"cz q[{a}],q[{b}];", (2,), (a, b), "equivalent",
                       0.03, 0.02, 0.9, 200, 100, 106)
    lab = Lab(KnownGainChip(h, FaultModel(), 1), ShotBudget(100), 0)
    step(cert, 101, lab, None, None, snap, 6)
    assert cert.status is Status.CANCELLED and lab.budget.spent == 0
