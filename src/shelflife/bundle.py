"""Keep or recompile, for the user's own circuit: `save` makes a .shelf file and `check` judges it.

A .shelf file is a zip with original.qpy, compiled.qpy and meta.json. Circuits are stored as QPY
because OpenQASM loses the layout, and the same-job proof then fails.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, qasm2, qpy
from qiskit.circuit import ControlFlowOp
from qiskit.transpiler import generate_preset_pass_manager

from . import __version__
from .chip import CHIPS, FIRST_DAY, ChipHistory
from .circuits import BASIS, prove, target_for
from .decide import WINDOW, decide, rates, score

FORMAT = 1
MEMBERS = ("original.qpy", "compiled.qpy", "meta.json")
MAX_BYTES = 50_000_000  # per file, before and after unzipping
MIN_HISTORY = 7  # days
OLD, TOO_OLD = 3, 7  # days since the newest data


class InputError(ValueError):
    """The user's file or option cannot be used. The message says what to do."""


def attempt(work, message: str):
    """Run `work`, turning any failure, including a crash in Qiskit's Rust code, into an InputError."""
    try:
        return work()
    except InputError:
        raise
    except BaseException as exc:
        if isinstance(exc, Exception) or type(exc).__name__ == "PanicException":
            detail = " ".join(str(exc).split())[:200]
            raise InputError(f"{message}: {detail}" if detail else message) from None
        raise


# ------------------------------------------------------------------ reading

def read_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise InputError(f"there is no file called {path}")
    if path.stat().st_size > MAX_BYTES:
        raise InputError(f"{path.name} is larger than {MAX_BYTES // 10**6} MB")
    return attempt(path.read_bytes, f"{path.name} could not be read")


def load_qpy(data: bytes, name: str) -> QuantumCircuit:
    """QPY is plain data: loading it runs no code from the file."""
    found = attempt(lambda: qpy.load(io.BytesIO(data)), f"{name} is not a readable QPY file")
    if len(found) != 1 or not isinstance(found[0], QuantumCircuit):
        raise InputError(f"{name} must hold exactly one circuit")
    return found[0]


def read_circuit(path: Path) -> QuantumCircuit:
    """Read OpenQASM 2, OpenQASM 3 or QPY, decided by content and not by file name."""
    data = read_bytes(path)
    if data.startswith(b"QISKIT"):
        qc = load_qpy(data, path.name)
    else:
        text = attempt(lambda: data.decode("utf-8-sig"), f"{path.name} is neither text nor QPY")
        # the version statement comes first; a comment may name another version
        version = re.match(r"\s*OPENQASM\s+([23])\b", re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.S))
        if version and version[1] == "3":
            qc = attempt(lambda: load_qasm3(text), f"{path.name} is not valid OpenQASM 3")
        elif version:
            # no include path: a circuit file must not pull in other files
            qc = attempt(lambda: qasm2.loads(text, include_path=(),
                                             custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS),
                         f"{path.name} is not valid OpenQASM 2")
        else:
            raise InputError(f"{path.name} is not a circuit. Use OpenQASM 2, OpenQASM 3 or QPY")
    if why := problem(qc):
        raise InputError(f"{path.name} cannot be used: {why}")
    return qc


def load_qasm3(text: str) -> QuantumCircuit:
    try:
        import qiskit_qasm3_import
    except ImportError:
        raise InputError("OpenQASM 3 needs one extra package. Run `pip install qiskit-qasm3-import`, "
                         "or save the circuit as OpenQASM 2 or QPY") from None
    return qiskit_qasm3_import.parse(text)


def problem(qc: QuantumCircuit) -> str | None:
    """Why this circuit is not supported, or None."""
    if any(isinstance(i.operation, ControlFlowOp) for i in qc.data):
        return "it has control flow (if, for, while or switch), which is not supported"
    if qc.num_parameters:
        names = ", ".join(sorted(p.name for p in qc.parameters)[:5])
        return f"it has parameters without a value: {names}. Assign them first"
    if qc.layout is not None:
        return "it is already compiled. Save the original circuit instead"
    measured, written = set(), set()
    for inst in qc.data:
        name = inst.operation.name
        if name == "barrier":
            continue
        if name == "reset":
            return "it resets a qubit, which is not supported"
        if measured & set(inst.qubits):
            return "it uses a qubit again after measuring it (mid-circuit measurement), which is not supported"
        if name == "measure":
            measured |= set(inst.qubits)
            if written & set(inst.clbits):
                return "two measurements write to the same classical bit"
            written |= set(inst.clbits)
    if not measured:
        return "it has no measurement, so it has no result to protect. Add one, for example with measure_all()"
    return None


# --------------------------------------------------------------- days and compiling

def day_number(when: date) -> int:
    return (when - FIRST_DAY).days


def day_date(day: int) -> date:
    return FIRST_DAY + timedelta(days=day)


def pick_day(h: ChipHistory, day: int | None, when: str | None) -> int:
    """The chosen day, or the newest one. Day 0 is 1 February 2026."""
    if when is not None:
        try:
            day = day_number(date.fromisoformat(when))
        except ValueError:
            raise InputError(f"{when!r} is not a date. Write it as YYYY-MM-DD") from None
    if day is None:
        return h.n_days - 1
    if not 0 <= day < h.n_days:
        raise InputError(f"there is no data for {day_date(day) if -10**5 < day < 10**5 else f'day {day}'}. This copy has day 0 "
                         f"({FIRST_DAY}) to day {h.n_days - 1} ({day_date(h.n_days - 1)}). "
                         "`shelflife fetch --latest` gets newer data")
    return day


def compile_for(qc: QuantumCircuit, h: ChipHistory, day: int) -> QuantumCircuit:
    """Qiskit level 3, using only what was published by `day`."""
    snap = h.snapshot(day)
    if qc.num_qubits > snap.qubit_ok.sum():
        raise InputError(f"the circuit needs {qc.num_qubits} qubits, but {h.chip} has "
                         f"{snap.qubit_ok.sum()} working ones on that day")

    def work():
        return generate_preset_pass_manager(3, target=target_for(snap), seed_transpiler=0).run(qc)
    out = attempt(work, "Qiskit could not compile this circuit")
    if extra := {i.operation.name for i in out.data} - {*BASIS, "measure", "barrier"}:
        raise InputError(f"the circuit uses operations that cannot be scored: {', '.join(sorted(extra))}")
    return out


def age_advice(h: ChipHistory, today: date | None = None) -> tuple[int, str, str]:
    """Days since this chip's newest data, that fact in words, and what the user can do about it."""
    newest = day_date(h.n_days - 1)
    age = ((today or datetime.now(UTC).date()) - newest).days
    if (h.newest_anywhere - newest).days > OLD:  # the download is newer, so the chip itself went silent
        return age, f"{h.chip} has published nothing since {newest}, {age} days ago", "Choose another chip"
    return age, f"The newest data here is {age} days old", "Run `shelflife fetch --latest`"


def broken_part(c: QuantumCircuit, h: ChipHistory, day: int) -> str | None:
    """The first qubit or link this circuit uses that has no working value on `day`."""
    links = {tuple(e): k for k, e in enumerate(h.edges.tolist())}
    for inst in c.data:
        q = sorted(c.find_bit(x).index for x in inst.qubits)
        name = inst.operation.name
        if name == "cz":
            k = links.get(tuple(q))
            if k is None or not np.isfinite(h.cz[day, k]):
                return f"the link between qubits {q[0]} and {q[1]}"
        elif name in ("sx", "x") and not np.isfinite(h.sx[day, q[0]]):
            return f"qubit {q[0]}"
        elif name == "measure" and not np.isfinite(h.p01[day, q[0]] + h.p10[day, q[0]]):
            return f"the readout of qubit {q[0]}"
    return None


def history_days(h: ChipHistory, day: int) -> int:
    """How many of the last WINDOW days, up to and including `day`, brought new gate or readout data."""
    return int(h.published[max(0, day - WINDOW + 1):day + 1].sum())


# ---------------------------------------------------------------------- bundles

@dataclass
class Bundle:
    original: QuantumCircuit
    compiled: QuantumCircuit
    chip: str
    day: int

    def write(self, path: Path):
        def raw(qc):
            qc = qc.copy()
            qc.metadata = {}  # may hold anything, and is not needed
            out = io.BytesIO()
            qpy.dump(qc, out)
            return out.getvalue()
        meta = dict(format=FORMAT, chip=self.chip, day=self.day, date=str(day_date(self.day)),
                    circuit=self.original.name, qubits=self.original.num_qubits, made_with=f"shelflife {__version__}",
                    data="Qiskit Calibration Drift, CC BY 4.0")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in zip(MEMBERS, (raw(self.original), raw(self.compiled), json.dumps(meta, indent=1))):
                # a fixed time stamp, so files do not reveal when they were made
                z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data)
        attempt(lambda: path.write_bytes(out.getvalue()), f"{path} could not be written")


def make(qc: QuantumCircuit, h: ChipHistory, day: int) -> Bundle:
    compiled = compile_for(qc, h, day)
    ok, why = prove(qc, compiled)
    if not ok:
        raise InputError(f"the compiled circuit could not be proven to do the same job ({why.replace('_', ' ')}), "
                         "so nothing was saved")
    return Bundle(qc, compiled, h.chip, day)


def read_bundle(path: Path) -> Bundle:
    data = read_bytes(path)
    bad = f"{path.name} is not a usable .shelf file"

    def unzip():
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sorted(z.namelist()) != sorted(MEMBERS):
                raise InputError(f"{bad}: it must hold {', '.join(MEMBERS)} and nothing else")
            if any(z.getinfo(n).file_size > MAX_BYTES for n in MEMBERS):
                raise InputError(f"{bad}: a file inside it is too large")
            return [z.read(n) for n in MEMBERS]
    original, compiled, meta = attempt(unzip, bad)
    meta = attempt(lambda: json.loads(meta), bad)
    if not isinstance(meta, dict) or meta.get("format") != FORMAT:
        raise InputError(f"{bad}: unknown format. It may come from a newer version of shelflife")
    chip, day = meta.get("chip"), meta.get("day")
    if chip not in CHIPS:
        raise InputError(f"{bad}: unknown chip {chip!r}")
    if type(day) is not int or not 0 <= day < 10**5:
        raise InputError(f"{bad}: bad day {day!r}")
    b = Bundle(load_qpy(original, "original.qpy"), load_qpy(compiled, "compiled.qpy"), chip, day)
    if why := problem(b.original):
        raise InputError(f"{bad}: {why}")
    if extra := {i.operation.name for i in b.compiled.data} - {*BASIS, "measure", "barrier"}:
        raise InputError(f"{bad}: the compiled circuit has unexpected operations: {', '.join(sorted(extra))}")
    return b


# ------------------------------------------------------------------------ check

@dataclass
class Answer:
    answer: str  # KEEP, RECOMPILE or NOT SURE
    reason: str
    next_step: str
    chip: str
    day: int
    date: str  # the day the answer is for
    data_date: str  # the newest data on this computer
    compiled_on: str
    score_old: float | None = None  # chance that no gate or readout fails, on the 14-day median
    score_new: float | None = None
    warning: str | None = None
    no_new_version: str | None = None  # why there is no circuit for this day, if one was asked for

    def to_dict(self):
        return asdict(self)


def check(b: Bundle, h: ChipHistory, day: int | None = None, today: date | None = None,
          want_new: bool = False) -> tuple[Answer, Bundle | None]:
    """Judge a saved circuit on `day`, by default the newest one. Uses no data from after that day.

    Also returns the circuit compiled for that day, if one was made and proven.
    """
    chosen, newest = day is not None, h.n_days - 1
    day = newest if day is None else day
    if day < b.day:
        raise InputError(f"this circuit was compiled on {day_date(b.day)}, so it cannot be checked for "
                         f"{day_date(day)}. Choose a later day, or run `shelflife fetch --latest`")
    if b.compiled.num_qubits != h.n_qubits:
        raise InputError(f"the compiled circuit has {b.compiled.num_qubits} qubits, but {h.chip} has {h.n_qubits}")
    answer = Answer("", "", "", h.chip, day, str(day_date(day)), str(day_date(newest)), str(day_date(b.day)))

    def finish(name, reason, new=None):
        answer.answer, answer.reason = name, reason
        answer.next_step = {
            "KEEP": "Keep the circuit you have, and check again when new data is published.",
            "RECOMPILE": "Use the version compiled for this day. `--out new.shelf` saves it.",
            "NOT SURE": "Keep the circuit you have, unless you can test both."}[name]
        return answer, new

    if not chosen:
        age, fact, advice = age_advice(h, today)
        if age > OLD:
            answer.warning = f"{fact}. {advice}."
        if age > TOO_OLD:
            answer.warning = None  # the reason already says it
            answer.no_new_version = "the data is too old"
            found = finish("NOT SURE", f"{fact}, too old to judge today's chip.")
            answer.next_step = f"{advice}, or judge a past day with --day or --date."
            return found

    broken = broken_part(b.compiled, h, day)
    if broken and not want_new:
        return finish("RECOMPILE", f"On this day {broken} is reported as broken, and your circuit uses it.")
    new, why_not = None, None
    try:
        new = make(b.original, h, day)
    except InputError as exc:
        why_not = answer.no_new_version = str(exc)
    if broken:
        return finish("RECOMPILE", f"On this day {broken} is reported as broken, and your circuit uses it.", new)
    if new is None:
        return finish("NOT SURE", f"No new version could be made: {why_not}.")
    ok, why = prove(b.original, b.compiled)
    if not ok:
        return finish("NOT SURE", "The saved compiled circuit could not be proven to do the same job as the "
                                  f"original ({why.replace('_', ' ')}).", new)
    if (days := history_days(h, day)) < MIN_HISTORY:
        return finish("NOT SURE", f"The chip published new data on only {days} of the last {WINDOW} days, and the "
                                  f"rule needs at least {MIN_HISTORY}.", new)
    recent, days = rates(h, day, WINDOW), min(WINDOW, day + 1)
    old_score, new_score = score(b.compiled, recent), score(new.compiled, recent)
    answer.score_old, answer.score_new = round(old_score, 6), round(new_score, 6)
    name = decide(new_score - old_score)
    points = 100 * (new_score - old_score)
    text = f"from {100 * old_score:.1f}% to {100 * new_score:.1f}%"
    return finish(name, {
        "KEEP": "Recompiling would not raise the chance of an error-free run, judged on the last "
                f"{days} days ({100 * old_score:.1f}% now, {100 * new_score:.1f}% recompiled).",
        "RECOMPILE": f"Recompiling raises the chance of an error-free run {text}, judged on the last {days} days.",
        "NOT SURE": f"Recompiling would add only {points:.2f} points to the chance of an error-free run, "
                    "which is too little to call."}[name], new)


BADGE = {"KEEP": ("fresh", "brightgreen"), "RECOMPILE": ("recompile", "orange"), "NOT SURE": ("not sure", "lightgrey")}


def badge(a: Answer) -> dict:
    """The shields.io endpoint format, https://shields.io/badges/endpoint-badge"""
    word, colour = BADGE[a.answer]
    return dict(schemaVersion=1, label="compiled circuit", message=f"{word}, {a.date}", color=colour)
