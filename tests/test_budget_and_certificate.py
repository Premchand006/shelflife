import pytest

from shelflife.budget import BudgetExhausted, ShotBudget
from shelflife.certificate import Certificate, InvalidTransition, Status


def make_cert(**kw):
    base = dict(
        chip="test", calibration_date="2026-01-01", baseline_qasm="a", candidate_qasm="b",
        baseline_layout=(0, 1), candidate_layout=(2, 3), equivalence="equivalent",
        proven_gain=0.03, gain_lower_bound=0.015, confidence=0.9, versions_tried=200, issued_day=10, expires_day=16,
    )
    return Certificate(**{**base, **kw})


def test_budget_refuses_overspend_and_records_nothing():
    b = ShotBudget(100)
    b.charge("skeptic", 60)
    with pytest.raises(BudgetExhausted):
        b.charge("judge", 41)
    assert (b.spent, b.remaining) == (60, 40)
    b.charge("judge", 40)
    assert b.remaining == 0 and b.by_purpose() == {"skeptic": 60, "judge": 40}


@pytest.mark.parametrize("shots", [0, -5])
def test_budget_rejects_non_positive_charges(shots):
    with pytest.raises(ValueError):
        ShotBudget(100).charge("x", shots)


def test_every_change_is_logged_with_a_reason():
    c = make_cert()
    before = c.id
    c.renew(13, 20, "retest passed")
    c.cancel(14, "retest failed")
    assert [e.kind for e in c.events] == ["issued", "renewed", "cancelled"]
    assert all(e.reason for e in c.events)
    assert c.status is Status.CANCELLED and c.id == before


def test_closed_certificates_cannot_be_reopened():
    c = make_cert()
    c.expire(16)
    for act in (lambda: c.renew(16, 30, "x"), lambda: c.cancel(17, "x"), lambda: c.expire(17)):
        with pytest.raises(InvalidTransition):
            act()


def test_cannot_expire_early_or_renew_late():
    with pytest.raises(InvalidTransition):
        make_cert().expire(15)
    with pytest.raises(InvalidTransition):
        make_cert().renew(17, 30, "late")


def test_cannot_promise_nothing():
    with pytest.raises(ValueError):
        make_cert(gain_lower_bound=0.0)
    with pytest.raises(ValueError):
        make_cert(gain_lower_bound=0.031)
