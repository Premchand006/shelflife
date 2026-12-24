"""Certificates and their life cycle (R9).

Days are integer indices into the chip's history. A certificate is only ever
changed through the methods here, and each change appends an event that says why.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum


class Status(str, Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class InvalidTransition(RuntimeError):
    pass


@dataclass(frozen=True)
class Event:
    day: int
    kind: str  # issued | retested | renewed | expired | cancelled
    reason: str


@dataclass
class Certificate:
    chip: str
    calibration_date: str
    baseline_qasm: str
    candidate_qasm: str
    baseline_layout: tuple[int, ...]
    candidate_layout: tuple[int, ...]
    equivalence: str  # verdict returned by the checker
    proven_gain: float  # lower bound on the average gain during the test window
    gain_lower_bound: float  # what is promised until expiry; smaller, to allow for drift
    confidence: float
    versions_tried: int
    issued_day: int
    expires_day: int
    status: Status = Status.ACTIVE
    events: list[Event] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.expires_day <= self.issued_day:
            raise ValueError("a certificate must expire after it is issued")
        if self.gain_lower_bound <= 0:
            raise ValueError("a certificate must promise a positive gain")
        if self.gain_lower_bound > self.proven_gain:
            raise ValueError("a certificate cannot promise more than was proven")
        if not self.events:
            self.events.append(
                Event(
                    self.issued_day,
                    "issued",
                    f"gain of at least {self.gain_lower_bound:.4f} after "
                    f"{self.versions_tried} versions",
                )
            )

    @property
    def id(self) -> str:
        """Content hash of the claim. Renewal and cancellation do not change it."""
        claim = {
            k: v for k, v in asdict(self).items() if k not in ("status", "events", "expires_day")
        }
        return hashlib.sha256(json.dumps(claim, sort_keys=True).encode()).hexdigest()[:12]

    def _require_active(self, day: int) -> None:
        if self.status is not Status.ACTIVE:
            raise InvalidTransition(f"certificate is already {self.status.value}")
        if day < self.events[-1].day:
            raise InvalidTransition("events must be recorded in date order")

    def record_retest(self, day: int, reason: str) -> None:
        self._require_active(day)
        self.events.append(Event(day, "retested", reason))

    def renew(self, day: int, new_expiry: int, reason: str) -> None:
        self._require_active(day)
        if day > self.expires_day:
            raise InvalidTransition("cannot renew after the expiry date")
        if new_expiry <= self.expires_day:
            raise InvalidTransition("a renewal must extend the expiry date")
        self.expires_day = new_expiry
        self.events.append(Event(day, "renewed", reason))

    def cancel(self, day: int, reason: str) -> None:
        self._require_active(day)
        self.status = Status.CANCELLED
        self.events.append(Event(day, "cancelled", reason))

    def expire(self, day: int) -> None:
        self._require_active(day)
        if day < self.expires_day:
            raise InvalidTransition("the expiry date has not been reached")
        self.status = Status.EXPIRED
        self.events.append(Event(day, "expired", f"reached day {self.expires_day}"))

    def to_dict(self) -> dict:
        return {"id": self.id, **asdict(self), "status": self.status.value}
