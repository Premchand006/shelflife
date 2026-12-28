"""Build a season file from published data.

    uv run shelflife fetch --latest
    uv run python arena/new_season.py --from 2027-04-01 --to 2027-04-30 --name season_1

Each decision compares a circuit compiled that day with one compiled 14 days earlier. The answer
is the difference in simulated success on the next day's published rates. Dates are refused until
that next day is complete, and a decision is left out if its next day brought no new gate or readout
data, because the player would already hold the answer. `ibm_fez` is not offered: it is kept for locked tests.
"""
import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "experiments")]

from decide_test import TUNING, days_to_test, true_spec  # noqa: E402
from score import HISTORY, NAME  # noqa: E402

from shelflife import MAX_WORKERS, chip as chips  # noqa: E402
from shelflife.bundle import day_date, day_number  # noqa: E402
from shelflife.circuits import (QBENCH_MIX, CompileError, Version, benchmark, compile_version,  # noqa: E402
                                target_for)
from shelflife.decide import WINDOW  # noqa: E402
from shelflife.fetch import newest_day  # noqa: E402
from shelflife.noise import success_probability  # noqa: E402

AGE = 14
FIELDS = {"sx": "sx", "read_0_as_1": "p10", "read_1_as_0": "p01"}


def counts(c):
    """How often a compiled circuit uses each part. `x` and `sx` have the same error rate."""
    out = {"sx": Counter(), "cz": Counter(), "measure": Counter()}
    for i in c.data:
        q = sorted(c.find_bit(x).index for x in i.qubits)
        kind = {"x": "sx"}.get(i.operation.name, i.operation.name)
        if kind in out:
            out[kind]["-".join(map(str, q))] += 1
    return {k: dict(sorted(v.items())) for k, v in out.items()}


def cases_for(job):
    chip, path, last, task, days, ranked = job
    h, made, out = chips.ChipHistory(chip, path=path, last_day=last), {}, []

    def compiled(d):
        if d not in made:
            try:
                made[d] = compile_version(task, Version(None, 3, 0), target_for(h.snapshot(d)))
            except CompileError:
                made[d] = None
        return made[d]
    for d in days:
        if ranked and not h.published[d + 1]:
            continue  # nothing new was published, so the answer is already in the history
        old, new = compiled(d - AGE), compiled(d)
        if old is None or new is None:
            continue
        spec, correct = true_spec(h, d + 1), benchmark(task)[1]
        true = success_probability(new, correct, spec) - success_probability(old, correct, spec)
        out.append(dict(chip=chip, day=d, circuit=task, old=counts(old), new=counts(new), true=round(true, 6)))
    return out


def build(name, chip_list, path, last, days, ranked=True):
    """`last` maps each chip to its last day of data. Cases are in date order, which players rely on."""
    jobs = [(c, path, last[c], t, days, ranked) for c in chip_list for t in QBENCH_MIX]
    with ProcessPoolExecutor(MAX_WORKERS) as ex:
        cases = [x for part in ex.map(cases_for, jobs) for x in part]
    if missing := set(chip_list) - {x["chip"] for x in cases}:
        raise SystemExit(f"No day in this range can be scored for {', '.join(sorted(missing))}.")
    cases.sort(key=lambda x: x["day"])
    log, first = {}, min(days) - WINDOW + 1
    for c in chip_list:
        h = chips.ChipHistory(c, path=path, last_day=last[c])
        clean = lambda column: [float(f"{x:.6g}") if np.isfinite(x) else None for x in column[first:max(days) + 1]]
        mine = [x[side] for x in cases if x["chip"] == c for side in ("old", "new")]
        qubits = sorted({q for m in mine for kind in m for part in m[kind] for q in part.split("-")}, key=int)
        links = {f"{a}-{b}": k for k, (a, b) in enumerate(h.edges.tolist())}
        used = sorted({p for m in mine for p in m["cz"]}, key=links.get)
        log[c] = dict(first_day=first, cz={p: clean(h.cz[:, links[p]]) for p in used},
                      **{k: {q: clean(getattr(h, f)[:, int(q)]) for q in qubits} for k, f in FIELDS.items()})
    assert set(HISTORY) <= set(next(iter(log.values())))
    return dict(name=name, ranked=ranked, window=WINDOW, age=AGE, from_date=str(day_date(min(days))),
                to_date=str(day_date(max(days))), data="Qiskit Calibration Drift, CC BY 4.0", cases=cases, rates=log)


def refuse(first, last_day, newest, today):
    """Why these dates cannot be used yet, or None. `newest` maps each chip to its newest data."""
    if last_day < first:
        return "--to is before --from"
    if day_number(first) < AGE + WINDOW:
        return f"the first possible date is {day_date(AGE + WINDOW)}"
    answer = last_day + timedelta(days=1)
    if answer >= today:
        return f"the answers for {last_day} need the data of {answer}, and that day is not over yet"
    for c, day in newest.items():
        # data from a later day shows that the answer day itself is complete
        if day is None or day <= answer:
            return (f"{c} has data up to {day}, and this season needs data from after {answer}. Run `shelflife fetch "
                    "--latest`, or choose other chips with --chip")
    return None


def save(season):
    out = HERE / "seasons" / f"{season['name']}.json"
    head = {k: v for k, v in season.items() if k not in ("cases", "rates")}
    text = json.dumps(head, indent=1)[:-2] + ',\n "cases": [\n' + ",\n".join(json.dumps(c) for c in season["cases"])
    text += '\n ],\n "rates": {\n' + ",\n".join(
        f'  "{c}": {{"first_day": {r["first_day"]},\n' + ",\n".join(
            f'   "{k}": {{\n' + ",\n".join(f'    "{p}": {json.dumps(v, separators=(",", ":"))}' for p, v in r[k].items()) + "}"
            for k in HISTORY) + "}" for c, r in season["rates"].items()) + "\n }\n}\n"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {out.name}: {len(season['cases'])} decisions, {out.stat().st_size // 1024} KB")


def practice():
    """The 960 decisions of the tuning study, whose answers are public."""
    n = (chips.LAST_DAY - chips.FIRST_DAY).days + 1
    days = [d for d in days_to_test(n) if d - AGE in days_to_test(n)]
    last = dict.fromkeys(chips.TUNING_CHIPS, chips.LAST_DAY)
    season = build("practice", chips.TUNING_CHIPS, chips.DAILY, last, days, ranked=False)
    saved = json.loads(TUNING.read_text(encoding="utf-8"))
    known = {tuple(r[:3]): r[4] for r in saved["rows"] if r[3] == AGE}
    if {(c["chip"], c["circuit"], c["day"]): c["true"] for c in season["cases"]} != known:
        raise SystemExit("These answers differ from results/decide_tuning.json, so nothing was saved. Build on Linux.")
    save(season)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--from", dest="first", type=date.fromisoformat)
    p.add_argument("--to", dest="last", type=date.fromisoformat)
    p.add_argument("--name")
    p.add_argument("--chip", action="append", choices=chips.TUNING_CHIPS, help="repeat for several; default: both")
    p.add_argument("--practice", action="store_true", help="rebuild the practice season")
    a = p.parse_args()
    if a.practice:
        return practice()
    if not (a.first and a.last and a.name):
        p.error("--from, --to and --name are needed")
    if not NAME.fullmatch(a.name) or (HERE / "seasons" / f"{a.name}.json").exists():
        p.error("choose a new season name with only a-z, 0-9 and _")
    if not chips.LIVE.exists():
        p.error("run `shelflife fetch --latest` first")
    chosen = a.chip or list(chips.TUNING_CHIPS)
    newest = {c: newest_day(chips.LIVE, c) for c in chosen}
    if why := refuse(a.first, a.last, newest, datetime.now(UTC).date()):
        p.error(why)
    save(build(a.name, chosen, chips.LIVE, newest, range(day_number(a.first), day_number(a.last) + 1)))


if __name__ == "__main__":
    main()
