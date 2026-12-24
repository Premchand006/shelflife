"""Expiry dates: a forecast learned from how long earlier claims lasted."""

from __future__ import annotations

import math

CAP_DAYS = 14


def lifetime(true_gains, promise: float) -> int:
    """Whole days after issue before the true gain first drops below the promise.

    ``true_gains[0]`` is the issue day. If it never drops, the full follow-up is returned.
    """
    for day, g in enumerate(true_gains):
        if g < promise:
            return max(day - 1, 0)
    return len(true_gains) - 1


def forecast_days(past_lifetimes, alpha: float = 0.1, cap: int = CAP_DAYS) -> int | None:
    """Days that a new claim should outlast with probability at least 1 - alpha.

    Past lifetimes must come from claims followed for at least ``cap`` days. The
    k-th smallest with k = floor(alpha (n + 1)) is valid when claims are
    exchangeable. With fewer than 1/alpha - 1 claims no honest date exists: None.
    """
    y = sorted(min(int(t), cap) for t in past_lifetimes)
    k = math.floor(alpha * (len(y) + 1) + 1e-9)
    return y[k - 1] if k >= 1 else None
