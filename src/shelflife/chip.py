"""Chip history: turn the public calibration log into daily snapshots and replay them.

Day ``d`` means "what had been published by 00:00 UTC on that date". Rebuilding
uses ``observed_time`` (when a value became visible), never ``calibrated_time``.
"""

from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

import duckdb
import numpy as np

DATA_REVISION = "f7f12ba79292f8fe5df3baec4ca0e51925ea8660"
DATA_URL = (
    "https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift/resolve/"
    f"{DATA_REVISION}/data/train-00000-of-00001.parquet"
)
DATA_SHA256 = "9d749695ccec8d26c34f21b3c34cbabfa3797ddafc65d8bd9d871c6e7dc62e94"

ROOT = Path(__file__).resolve().parents[2]


def data_folder() -> Path:
    """SHELFLIFE_DATA if set, else the repo's data/, else a cache folder for this user."""
    if chosen := os.environ.get("SHELFLIFE_DATA"):
        return Path(chosen).expanduser().resolve()
    if (ROOT / "data").is_dir() and (ROOT / "pyproject.toml").exists():
        return ROOT / "data"
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "shelflife"


DATA = data_folder()
RAW = DATA / "raw" / "calibration.parquet"  # pinned: v1's results depend on these two
DAILY = DATA / "processed" / "daily.parquet"
LIVE = DATA / "live" / "daily.parquet"  # newest version, from `shelflife fetch --latest`

FIRST_DAY, LAST_DAY = date(2026, 2, 1), date(2026, 12, 14)  # marrakesh stops on 15 Dec
TUNING_CHIPS = ("ibm_marrakesh", "ibm_kingston")
SEALED_CHIP = "ibm_fez"
CHIPS = (*TUNING_CHIPS, SEALED_CHIP)

QUBIT_FAMILIES = ("T1", "T2", "sx_error", "prob_meas0_prep1", "prob_meas1_prep0")


class FutureDataError(RuntimeError):
    """The agent asked for data that had not been published yet."""


class SealedChipError(RuntimeError):
    """The unseen test chip was opened before the final run."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def prepare(raw: Path | list[Path] = RAW, out: Path = DAILY) -> Path:
    """Condense the raw event log to the last published value per property per day.

    Only the columns named here are read, so the non-commercial ``SN`` column is
    never touched.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    text = lambda p: "'" + p.as_posix().replace("'", "''") + "'"
    files = "[" + ", ".join(map(text, raw if isinstance(raw, list) else [raw])) + "]"
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    families = ", ".join(f"'{f}'" for f in (*QUBIT_FAMILIES, "cz_error"))
    con.execute(
        f"""
        COPY (
          WITH src AS (
            SELECT backend, property_family AS family,
                   CASE WHEN qubit_b IS NULL THEN qubit_a
                        ELSE least(qubit_a, CAST(qubit_b AS BIGINT)) END AS a,
                   CASE WHEN qubit_b IS NULL THEN -1
                        ELSE greatest(qubit_a, CAST(qubit_b AS BIGINT)) END AS b,
                   -- T1/T2 are sometimes in seconds although labelled 'us'
                   CASE WHEN property_family IN ('T1','T2') AND value < 0.002
                        THEN value * 1e6 ELSE value END AS value,
                   is_failure_ceiling AS failed, observed_time, calibrated_time
            FROM read_parquet({files})
            WHERE property_family IN ({families})
              AND backend IN ('ibm_marrakesh','ibm_kingston','ibm_fez')
          )
          SELECT backend, family, a, b,
                 -- visible from the first midnight at or after it was observed
                 CAST(date_trunc('day', observed_time - INTERVAL 1 MICROSECOND) AS DATE) + 1 AS day,
                 arg_max(CASE WHEN failed THEN NULL ELSE value END,
                         (observed_time, calibrated_time)) FILTER (WHERE NOT failed) AS ok_value,
                 arg_max(failed, (observed_time, calibrated_time)) AS failed
          FROM src GROUP BY ALL ORDER BY backend, family, a, b, day
        ) TO {text(out)} (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )
    con.close()
    return out


@dataclass(frozen=True)
class Snapshot:
    """Published calibration on one day. Failed or missing entries are NaN."""

    chip: str
    day: int
    date: date
    t1: np.ndarray  # microseconds, per qubit
    t2: np.ndarray
    sx: np.ndarray
    p01: np.ndarray  # P(read 0 | prepared 1)
    p10: np.ndarray  # P(read 1 | prepared 0)
    edges: np.ndarray  # (E, 2), each row a < b
    cz: np.ndarray  # per edge

    @cached_property
    def edge_index(self) -> dict[tuple[int, int], int]:
        return {(int(a), int(b)): i for i, (a, b) in enumerate(self.edges)}

    @property
    def qubit_ok(self) -> np.ndarray:
        return np.isfinite(self.t1 + self.t2 + self.sx + self.p01 + self.p10)

    @property
    def edge_ok(self) -> np.ndarray:
        q = self.qubit_ok
        return np.isfinite(self.cz) & q[self.edges[:, 0]] & q[self.edges[:, 1]]


class ChipHistory:
    """The whole history of one chip. For the simulator and evaluation code only."""

    def __init__(self, chip: str, unseal: bool = False, path: Path = DAILY, last_day: date = LAST_DAY):
        if chip == SEALED_CHIP and not unseal:
            raise SealedChipError(f"{chip} is reserved for the final run")
        self.chip = chip
        self.newest_anywhere = last_day  # newest day of any chip in the same file; `fetch` sets it for live data
        con = duckdb.connect()
        df = con.sql(
            "SELECT family, a, b, day, ok_value, failed FROM read_parquet(?) WHERE backend = ?",
            params=[str(path), chip],
        ).df()
        con.close()
        self.n_days = (last_day - FIRST_DAY).days + 1
        self.n_qubits = int(max(df.a.max(), df.b.max())) + 1
        idx = (df.day.to_numpy().astype("datetime64[D]") - np.datetime64(FIRST_DAY)).astype(int)
        df = df.assign(i=np.clip(idx, 0, None))
        df = df[df.i < self.n_days]

        def grid(sub, col, n):
            """Forward-fill the last published value; a failed latest value is NaN."""
            val = np.full((self.n_days, n), np.nan)
            sub = sub.sort_values("i", kind="stable")
            val[sub.i, sub[col]] = np.where(sub.failed, np.inf, sub.ok_value)  # inf = failed
            for d in range(1, self.n_days):
                gap = np.isnan(val[d])
                val[d, gap] = val[d - 1, gap]
            val[np.isinf(val)] = np.nan
            return val

        # days with a new gate or readout value; the grids below carry old values forward
        self.published = np.zeros(self.n_days, bool)
        self.published[df.i[~df.family.isin(("T1", "T2"))].unique()] = True

        cz = df[df.family == "cz_error"]
        self.edges = np.array(sorted(set(zip(cz.a, cz.b))), dtype=int)
        lookup = {tuple(e): k for k, e in enumerate(self.edges.tolist())}
        cz = cz.assign(e=[lookup[k] for k in zip(cz.a, cz.b)])
        self.cz = grid(cz, "e", len(self.edges))
        q = {f: grid(df[df.family == f], "a", self.n_qubits) for f in QUBIT_FAMILIES}
        self.t1, self.t2, self.sx = q["T1"], q["T2"], q["sx_error"]
        self.p01, self.p10 = q["prob_meas0_prep1"], q["prob_meas1_prep0"]

    def snapshot(self, day: int) -> Snapshot:
        if not 0 <= day < self.n_days:
            raise IndexError(f"day {day} is outside 0..{self.n_days - 1}")
        when = date.fromordinal(FIRST_DAY.toordinal() + day)
        frozen = []
        for arr in (self.t1, self.t2, self.sx, self.p01, self.p10):
            row = arr[day].copy()
            row.setflags(write=False)
            frozen.append(row)
        return Snapshot(self.chip, day, when, *frozen, self.edges.copy(), self.cz[day].copy())


class Replay:
    """The only view of chip history an agent gets: today and the past."""

    def __init__(self, history: ChipHistory, start_day: int):
        self.__history = history
        self.__today = start_day
        self.chip = history.chip

    @property
    def today(self) -> int:
        return self.__today

    def advance(self, days: int = 1) -> int:
        if days < 0:
            raise ValueError("time only moves forward")
        self.__today += days
        return self.__today

    def published(self, day: int | None = None) -> Snapshot:
        day = self.__today if day is None else day
        if day > self.__today:
            raise FutureDataError(f"day {day} is in the future (today is {self.__today})")
        return self.__history.snapshot(day)
