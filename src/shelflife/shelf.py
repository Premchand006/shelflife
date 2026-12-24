"""Turns approved claims into dated certificates, using lifetimes learned earlier."""

from __future__ import annotations

import json
from pathlib import Path

from .certificate import Certificate
from .chip import ROOT
from .expiry import forecast_days
from .pipeline import Agent, State

BANK = ROOT / "results" / "lifetimes.json"


def shelf_life(bank: Path = BANK, alpha: float = 0.1) -> int | None:
    """Days a new certificate should last, from claims on the two tuning chips."""
    if not bank.exists():
        return None
    return forecast_days(json.loads(bank.read_text())["lifetimes"], alpha)


def issue(agent: Agent, state: State) -> list[Certificate]:
    days = shelf_life(alpha=agent.s.alpha)
    return agent.certificates(state, lambda verdict: days)
