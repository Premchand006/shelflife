"""Expiry watch: cheap retests that renew, cancel or expire a certificate (R9)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .certificate import Certificate, Status
from .chip import Snapshot
from .judge import EProcess
from .world import Lab, Runnable


@dataclass(frozen=True)
class WatchRules:
    every: int = 1  # days between retests
    shots: int = 8192  # per circuit per retest
    batch_shots: int = 16
    cancel_error: float = 0.05  # chance that one retest cancels a claim that still holds
    renewals: int = 13


def broken_parts(cert: Certificate, snap: Snapshot) -> list[str]:
    """Free check: has the chip's own report marked a needed qubit or link as failed?"""
    out = [f"qubit {q}" for q in cert.candidate_layout if not snap.qubit_ok[q]]
    used = _links(cert.candidate_qasm)
    return out + [f"link {a}-{b}" for (a, b), ok in zip(snap.edges.tolist(), snap.edge_ok)
                  if (a, b) in used and not ok]


def _links(qasm: str) -> set[tuple[int, int]]:
    import re
    return {tuple(sorted(map(int, m))) for m in re.findall(r"cz q\[(\d+)\],\s*q\[(\d+)\]", qasm)}


def step(cert: Certificate, day: int, lab: Lab, new: Runnable, old: Runnable, snap: Snapshot,
         shelf_life: int, rules: WatchRules = WatchRules()) -> None:
    """Advance one certificate by one day. Every change is logged with its reason."""
    if cert.status is not Status.ACTIVE:
        return
    if bad := broken_parts(cert, snap):
        cert.cancel(day, f"the chip reports {', '.join(bad)} unavailable")
        return
    due = day >= cert.expires_day
    if not due and (day - cert.issued_day) % rules.every:
        return
    d = lab.paired_batches(new, old, day, rules.shots // rules.batch_shots, rules.batch_shots,
                           f"watch/{cert.id}")
    promise, seen = cert.gain_lower_bound, f"measured {100 * float(np.mean(d)):+.1f} points"
    # evidence that the average gain is BELOW the promise: test -D against -promise
    if EProcess().update(-d).log_e(-promise) >= math.log(1 / rules.cancel_error):
        cert.cancel(day, f"retest failed: {seen}, promised {100 * promise:.1f}")
        return
    cert.record_retest(day, f"no evidence of decay: {seen}")
    if due:
        done = sum(e.kind == "renewed" for e in cert.events)
        # each renewal is a new claim; these shares of alpha add up to at most alpha
        need = math.log((done + 1) * (done + 2) / (1 - cert.confidence))
        if done < rules.renewals and EProcess().update(d).log_e(promise) >= need:
            cert.renew(day, day + shelf_life, f"fresh proof: {seen}")
        else:
            cert.expire(day)
