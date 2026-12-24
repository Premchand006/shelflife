"""Shot budget: every hardware-like test must be paid for before it runs (R3)."""

from __future__ import annotations

from dataclasses import dataclass, field


class BudgetExhausted(RuntimeError):
    """Raised instead of running a test that the remaining budget cannot cover."""


@dataclass(frozen=True)
class Charge:
    purpose: str
    shots: int


@dataclass
class ShotBudget:
    total: int
    charges: list[Charge] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.total < 0:
            raise ValueError("budget must be non-negative")

    @property
    def spent(self) -> int:
        return sum(c.shots for c in self.charges)

    @property
    def remaining(self) -> int:
        return self.total - self.spent

    def can_afford(self, shots: int) -> bool:
        return shots <= self.remaining

    def charge(self, purpose: str, shots: int) -> None:
        """Record a charge, or raise without recording anything."""
        if shots <= 0:
            raise ValueError("a charge must be a positive number of shots")
        if not self.can_afford(shots):
            raise BudgetExhausted(
                f"{purpose} needs {shots} shots; {self.remaining} of {self.total} remain"
            )
        self.charges.append(Charge(purpose, shots))

    def by_purpose(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in self.charges:
            out[c.purpose] = out.get(c.purpose, 0) + c.shots
        return out
