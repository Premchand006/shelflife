"""Get chip history: the pinned file behind the published results, or the newest version."""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, date, datetime
from http.client import HTTPException
from pathlib import Path

import duckdb

from .chip import (CHIPS, DAILY, DATA_SHA256, DATA_URL, FIRST_DAY, LAST_DAY, LIVE, RAW, ChipHistory,
                   prepare, sha256)

DATASET = "phanerozoic/qiskit-calibration-drift"
HUB = "https://huggingface.co"
COLUMNS = {"backend", "property_family", "qubit_a", "qubit_b", "value", "is_failure_ceiling",
           "observed_time", "calibrated_time"}  # the only ones ever read


class DataError(RuntimeError):
    """The chip history is missing or cannot be used."""


def download(url: str, out: Path):
    """Save `url` to `out`, a temporary file that the caller checks and then moves."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as r, open(out, "wb") as f:
        total, done, shown = int(r.headers.get("Content-Length") or 0), 0, 0
        while block := r.read(1 << 20):
            f.write(block)
            done += len(block)
            if total and done * 4 // total > shown:
                shown = done * 4 // total
                print(f"  {25 * shown}%", flush=True)
    if total and done != total:
        raise DataError(f"the download stopped early, after {done:,} of {total:,} bytes")


def fetch_pinned() -> Path:
    """The exact file behind the published results, checked against a fixed hash."""
    if not RAW.exists() or sha256(RAW) != DATA_SHA256:
        part = RAW.with_suffix(".part")
        print("Downloading 125 MB of chip history...", flush=True)
        download(DATA_URL, part)
        if sha256(part) != DATA_SHA256:
            part.unlink()
            raise DataError("the download does not match the pinned file, so it was deleted. Try again")
        part.replace(RAW)
    return prepare()


def newest_revision() -> tuple[str, list[str]]:
    try:
        with urllib.request.urlopen(f"{HUB}/api/datasets/{DATASET}", timeout=60) as r:
            info = json.load(r)
        revision, names = info["sha"], [s["rfilename"] for s in info["siblings"]]
    except (ValueError, KeyError, TypeError, HTTPException):
        raise DataError("Hugging Face gave an answer that this version does not understand. Try again later") from None
    files = sorted(n for n in names if n.startswith("data/") and n.endswith(".parquet"))
    if not files:
        raise DataError("the dataset no longer has any data files where this version expects them")
    return revision, files


def build_live(raws: list[Path], revision: str) -> Path:
    """Check the raw files, condense them, and only then replace the previous live copy."""
    con = duckdb.connect()
    for raw in raws:
        try:
            found = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(raw)]).fetchall()}
        except duckdb.Error:
            raise DataError("the downloaded file is not a readable Parquet file") from None
        if missing := COLUMNS - found:
            raise DataError(f"the dataset has changed: it no longer has {', '.join(sorted(missing))}")
    con.close()
    part = prepare(raws, LIVE.with_suffix(".part"))
    if not newest_day(part, CHIPS[0]):
        raise DataError(f"the dataset has changed: it has no data for {CHIPS[0]}")
    part.replace(LIVE)
    LIVE.with_name("source.json").write_text(json.dumps(dict(
        dataset=DATASET, revision=revision, licence="CC BY 4.0",
        fetched=datetime.now(UTC).isoformat(timespec="seconds")), indent=1), encoding="utf-8")
    return LIVE


def fetch_latest() -> Path:
    """The newest published version, into live/. The pinned files are never touched."""
    revision, files = newest_revision()
    raws = [LIVE.with_name(f"raw-{i}.part") for i in range(len(files))]
    print("Downloading the newest chip history, about 125 MB. This can take a few minutes.", flush=True)
    try:
        for name, raw in zip(files, raws):
            download(f"{HUB}/datasets/{DATASET}/resolve/{revision}/{name}", raw)
        return build_live(raws, revision)
    except (duckdb.Error, HTTPException) as exc:
        raise DataError(f"the download could not be used ({type(exc).__name__})") from None
    finally:
        for p in (*raws, LIVE.with_suffix(".part")):
            p.unlink(missing_ok=True)


def newest_day(path: Path, chip: str) -> date | None:
    """The last day on which anything was published for this chip."""
    con = duckdb.connect()
    try:
        return con.execute("SELECT max(day) FROM read_parquet(?) WHERE backend = ?", [str(path), chip]).fetchone()[0]
    finally:
        con.close()


def newest_history(chip: str) -> ChipHistory:
    """The newest history on this computer: the live copy if there is one, else the pinned one.

    `ibm_fez` is opened here because answering a user is not tuning.
    """
    if LIVE.exists():
        path, last = LIVE, newest_day(LIVE, chip)
        # a day is named after the midnight that ends it, so today's readings carry tomorrow's date
        last = min(last, datetime.now(UTC).date()) if last else None
    elif DAILY.exists():
        path, last = DAILY, LAST_DAY
    else:
        raise DataError(f"there is no chip history in {DAILY.parents[1]}. Run: shelflife fetch --latest")
    if last is None or last < FIRST_DAY:
        raise DataError(f"the data has no history for {chip}")
    return ChipHistory(chip, unseal=True, path=path, last_day=last)
