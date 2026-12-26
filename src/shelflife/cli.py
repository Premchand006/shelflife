"""Command line: shelflife fetch | demo | dashboard | run | show | reproduce"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from .chip import DAILY, DATA_SHA256, DATA_URL, RAW, ROOT, prepare, sha256


def fetch(_):
    """Download the pinned calibration history, verify it, and build the daily table."""
    if not RAW.exists() or sha256(RAW) != DATA_SHA256:
        RAW.parent.mkdir(parents=True, exist_ok=True)
        part = RAW.with_suffix(".part")
        print("Downloading 125 MB of chip history...")
        with urllib.request.urlopen(DATA_URL, timeout=60) as r, open(part, "wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
        if sha256(part) != DATA_SHA256:
            part.unlink()
            raise SystemExit("The download does not match the pinned file, so it was deleted. Try again.")
        part.replace(RAW)
    print("Verified. Building", prepare().relative_to(ROOT))


def run(a):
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


def script(name, *args):
    if not (ROOT / "experiments" / name).exists():
        raise SystemExit("This command needs a clone of https://github.com/Premchand006/shelflife")
    raise SystemExit(subprocess.call([sys.executable, str(ROOT / "experiments" / name), *args]))


def main():
    p = argparse.ArgumentParser(prog="shelflife", description=__doc__)
    p.add_argument("--verbose", action="store_true", help="show warnings from the proof tool")
    sub = p.add_subparsers(required=True)
    sub.add_parser("fetch", help="download and prepare chip history").set_defaults(fn=fetch)
    d = sub.add_parser("demo", help="show saved certificates and how they ended")
    d.add_argument("--full", action="store_true", help="run the searches again, a few minutes")
    d.set_defaults(fn=demo)
    sub.add_parser("reproduce", help="rebuild every table from saved LLM replies").set_defaults(
        fn=lambda a: script("reproduce.py"))
    sub.add_parser("dashboard", help="open the dashboard").set_defaults(fn=lambda a: sys.exit(
        subprocess.call([sys.executable, "-m", "streamlit", "run", str(ROOT / "dashboard.py")])))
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
