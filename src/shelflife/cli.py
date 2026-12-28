"""Keep a compiled quantum circuit, or recompile it today? Replays real IBM calibration data."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .chip import CHIPS, ROOT


def fetch(a):
    """Get the pinned chip history behind the published results, or the newest version."""
    from .fetch import DataError, fetch_latest, fetch_pinned
    try:
        path = fetch_latest() if a.latest else fetch_pinned()
    except (DataError, OSError) as exc:
        raise SystemExit(f"Could not fetch the data: {exc}.")
    print("Ready:", path)


def bad_input(message):
    """Say what is wrong with the user's input and leave with code 2."""
    print(f"shelflife: {message}", file=sys.stderr)
    raise SystemExit(2)


def save(a):
    from . import bundle, fetch
    if a.chip not in CHIPS:
        bad_input(f"unknown chip {a.chip!r}. Choose from {', '.join(CHIPS)}.")
    try:
        qc = bundle.read_circuit(Path(a.file))
        h = fetch.newest_history(a.chip)
        day = bundle.pick_day(h, a.day, a.date)
        made = bundle.make(qc, h, day)
        made.write(Path(a.out))
    except (bundle.InputError, fetch.DataError) as exc:
        bad_input(f"{exc}.")
    print(f"Compiled for {a.chip} on {bundle.day_date(day)} (day {day}) and proven to do the same job.")
    if a.day is None and a.date is None:
        age, fact, advice = bundle.age_advice(h)
        if age > bundle.OLD:
            print(f"Warning: {fact}. {advice}, or this circuit may not fit today's chip.")
    print(f"Saved to {a.out}. Next: shelflife check {a.out}")


def bad_output(out, answer):
    """`--out` was asked for but could not be done. Code 1, so no script goes on with an older file."""
    print(f"shelflife: nothing was saved to {out}: {answer.no_new_version}.", file=sys.stderr)
    raise SystemExit(1)


def check(a):
    from . import bundle, fetch
    try:
        b = bundle.read_bundle(Path(a.file))
        h = fetch.newest_history(b.chip)
        day = None if a.day is None and a.date is None else bundle.pick_day(h, a.day, a.date)
        answer, new = bundle.check(b, h, day, want_new=bool(a.out))
        if a.out and new:
            new.write(Path(a.out))
        if a.badge:
            bundle.attempt(lambda: Path(a.badge).write_text(json.dumps(bundle.badge(answer)) + "\n", encoding="utf-8"),
                           f"{a.badge} could not be written")
    except (bundle.InputError, fetch.DataError) as exc:
        bad_input(f"{exc}.")
    if a.json:
        print(json.dumps(answer.to_dict(), indent=1))
        if a.out and not new:
            bad_output(a.out, answer)
        return
    print(f"{answer.answer}: {answer.reason}")
    if answer.warning:
        print(answer.warning)
    print(f"Chip: {answer.chip}. Answer for: {answer.date}. Compiled on: {answer.compiled_on}. "
          f"Newest data here: {answer.data_date}.")
    if a.out and not new:
        bad_output(a.out, answer)
    elif a.out:
        print(f"Saved the new version to {a.out}.")
    else:
        print(f"Next: {answer.next_step}")


def run(a):
    need_clone()
    from .circuits import TASKS
    if a.circuit not in TASKS:
        a.parser.error(f"unknown circuit {a.circuit!r}. Choose from {', '.join(TASKS)}.")
    from .llm import Claude, UsageLimit
    from .pipeline import Agent, Settings
    from .shelf import issue
    use_llm = a.llm or a.offline
    source = "llm" if use_llm else "evolution"
    s = Settings(chip=a.chip, task=a.circuit, day=a.day, seed=a.seed, budget=a.budget, source=source,
                 skeptic="llm" if use_llm else "greedy")
    agent = Agent(s, llm=Claude(offline=a.offline) if use_llm else None)
    thread = f"{s.chip}-{s.task}-{s.day}-{s.seed}-{s.budget}-{source}"
    try:
        state = agent.run_resumable(ROOT / "runs" / "checkpoints.sqlite", thread)
    except UsageLimit as exc:
        raise SystemExit(f"Stopped: {exc}\nRun the same command later. It continues from here.")
    certs = issue(agent, state)
    spent = sum(n for _, n in state["charges"])
    print(f"Tried {len(state['versions'])} versions, spent {spent:,} of {s.budget:,} shots.")
    print(f"The Judge saw {len(state['finalists'])} claims and approved "
          f"{sum(v['approved'] for v in state['verdicts'])}.")
    for c in certs:
        path = ROOT / "runs" / "certificates" / f"{c.id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(c.to_dict(), indent=1))
        print(f"  {describe(c.to_dict())}\n  saved to {path.relative_to(ROOT)}")
    if not certs:
        print("No certificate was issued: no gain could be proven.")


def demo(a):
    """Show the published certificates, or repeat the searches behind them."""
    if a.full:
        script("demo.py")
    certs = json.loads(saved("demo.json").read_text(encoding="utf-8"))
    print(f"{len(certs)} certificates from 40 searches, replayed from real IBM calibration data:\n")
    for c in certs:
        end = c["events"][-1]
        renewed = sum(e["kind"] == "renewed" for e in c["events"])
        times = {0: "", 1: ", renewed once"}.get(renewed, f", renewed {renewed} times")
        print(f"  {c['task_name']:<31}{c['chip']:<15}at least {100 * c['gain_lower_bound']:4.1f} points better, "
              f"{c['status']} on day {end['day'] - c['issued_day']}{times}")
    print("\nThese are saved results. Add --full to run the searches again, "
          "or see them drawn with: shelflife dashboard")


def saved(name: str) -> Path:
    """A published result: from the repo, or from the copy inside an installed wheel."""
    here = ROOT / "results" / name
    return here if here.exists() else Path(__file__).parent / "saved" / name


def describe(c: dict) -> str:
    return (f"Certificate {c['id']}: at least {100 * c['gain_lower_bound']:.1f} points better on "
            f"{c['chip']}, qubits {list(c['candidate_layout'])}, expected to last "
            f"{c['expires_day'] - c['issued_day']} days, {c['status']}")


def show(a):
    c = json.loads(Path(a.file).read_text())
    print(describe(c))
    for e in c["events"]:
        print(f"  day {e['day']}: {e['kind']}: {e['reason']}")


def need_clone():
    if not (ROOT / "experiments").is_dir():
        raise SystemExit("This command needs a clone of https://github.com/Premchand006/shelflife")


def dashboard(_):
    need_clone()
    raise SystemExit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(ROOT / "dashboard.py")]))


def script(name, *args):
    need_clone()
    raise SystemExit(subprocess.call([sys.executable, str(ROOT / "experiments" / name), *args]))


def main():
    p = argparse.ArgumentParser(prog="shelflife", description=__doc__)
    p.add_argument("--verbose", action="store_true", help="show warnings from the proof tool")
    sub = p.add_subparsers(required=True)
    v = sub.add_parser("save", help="compile a circuit for one chip and day, and save it as a .shelf file")
    v.add_argument("file", help="OpenQASM 2, OpenQASM 3 or QPY")
    v.add_argument("--chip", required=True, help=", ".join(CHIPS))
    v.add_argument("-o", "--out", required=True, help="the .shelf file to write")
    v.set_defaults(fn=save)
    c = sub.add_parser("check", help="keep the saved circuit, or recompile it?")
    c.add_argument("file", help="a .shelf file made by `save`")
    c.add_argument("--json", action="store_true", help="print the answer as JSON")
    c.add_argument("--badge", metavar="FILE", help="write a shields.io badge file")
    c.add_argument("--out", metavar="FILE", help="save the version compiled for this day, whatever the answer")
    c.set_defaults(fn=check)
    for q in (v, c):
        when = q.add_mutually_exclusive_group()
        when.add_argument("--day", type=int, help="day number, counted from 0 on 1 February 2026")
        when.add_argument("--date", help="YYYY-MM-DD. Without a day or date, the newest data is used")
    f = sub.add_parser("fetch", help="download chip history")
    f.add_argument("--latest", action="store_true", help="the newest version, kept apart from the pinned one")
    f.set_defaults(fn=fetch)
    d = sub.add_parser("demo", help="show saved certificates and how they ended")
    d.add_argument("--full", action="store_true", help="run the searches again, a few minutes")
    d.set_defaults(fn=demo)
    sub.add_parser("reproduce", help="rebuild every table from saved LLM replies").set_defaults(
        fn=lambda a: script("reproduce.py"))
    sub.add_parser("dashboard", help="open the dashboard").set_defaults(fn=dashboard)
    r = sub.add_parser("run", help="search for and certify one circuit")
    r.add_argument("--circuit", default="bv-6", help="for example bv-6, ghz-8 or qft-5")
    r.add_argument("--chip", choices=("ibm_kingston", "ibm_marrakesh"), default="ibm_kingston")
    r.add_argument("--day", type=int, default=100, help="start day, counted from 1 February 2026")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--budget", type=int, default=300_000, help="shots")
    r.add_argument("--llm", action="store_true", help="use Claude Haiku through your Claude plan")
    r.add_argument("--offline", action="store_true", help="LLM run from saved replies only")
    r.set_defaults(fn=run, parser=r)
    s = sub.add_parser("show", help="explain a saved certificate")
    s.add_argument("file")
    s.set_defaults(fn=show)
    a = p.parse_args()
    if a.verbose:
        os.environ["SHELFLIFE_VERBOSE"] = "1"  # worker processes inherit it
    a.fn(a)


if __name__ == "__main__":
    main()
