"""Fill in every measured number in README.md, docs/preprint.md and docs/launch.md.

The README and the launch notes have blocks between `<!-- generated: name -->` and
`<!-- end: name -->`. The preprint is written whole. Change this script, not those parts.
"""
import json
import re

from shelflife.chip import ROOT

read = lambda n: json.loads((ROOT / "results" / f"{n}.json").read_text(encoding="utf-8"))
tuning, final, locked, board = (read(n) for n in ("decide_tuning", "decide_final", "decide_locked", "scoreboard"))
AGE = str(locked["pass_mark"]["age"])
T, F = tuning["tables"][AGE]["all"], final["tables"][AGE]["all"]
V = final["verdict"]
ORDER = ("always", "today", "random", "never", "rule", "perfect")


def cells(v):
    """One policy as text: recompiles, helped, hurt and average gain, with 95% ranges."""
    span = lambda x, f: f"{x['ci95'][0]:{f}} to {x['ci95'][1]:{f}}"
    share = lambda x: f"{x['value']:.1f}% ({span(x, '.0f')})" if x["value"] else "0%"
    return [f"{v['recompiles']['value']:.0f}%", share(v["helped"]), share(v["hurt"]),
            f"{v['average_gain']['value']:+.2f} ({span(v['average_gain'], '+.2f')})" if v["average_gain"]["value"] else "0"]


def rows(table):
    return [(k, final["policies"][k], cells(table["policies"][k])) for k in ORDER]


def markdown(table):
    lines = ["| Policy | Recompiles | Helped | Hurt | Average gain, points |", "| --- | --- | --- | --- | --- |"]
    for k, name, c in rows(table):
        b = "**" if k == "rule" else ""
        lines.append("| " + " | ".join(f"{b}{x}{b}" for x in (name, *c)) + " |")
    return "\n".join(lines)


def missed(table):
    """Share of the useful recompiles that the rule skips."""
    p = table["policies"]
    return 100 * (1 - p["rule"]["helped"]["value"] / p["always"]["helped"]["value"])


def gap(table):
    d = table["rule_minus_always"]["average_gain"]
    return f"{d['value']:+.2f} points (95% range {d['ci95'][0]:+.2f} to {d['ci95'][1]:+.2f})"


OLDEST = str(max(final["ages"]))
BELOW = V["gain_always"] - V["gain_rule"]
AVERAGE = {k: F["policies"][k]["average_gain"]["value"] for k in ("always", "rule")}  # rounded as in the table
RESULT = "passed" if V["passed"] else "failed"
CLOSE = " It was close." if V["passed"] and BELOW > 0.2 else ""
HEADLINE = (f"On `ibm_fez`, with circuits {AGE} days old, the rule hurt in {V['hurt_rule']:.1f}% of {F['decisions']} decisions. "
            f"Always recompiling hurt in {V['hurt_always']:.1f}%.")
MARK = (f"The rule and its pass mark were fixed first, then tested once. The test {RESULT}.{CLOSE} The rule had to hurt at most half as "
        f"often as always recompiling, and gain on average no more than 0.25 points less. It gained {BELOW:.2f} points less: "
        f"{AVERAGE['rule']:.2f} against {AVERAGE['always']:.2f}.")
LIMITS = [
    f"**The rule avoids harm. It does not raise the average gain.** Its average on `ibm_fez` differs from always recompiling by {gap(F)}. "
    "If recompiling is free and only the average matters to you, always recompile.",
    f"**It skips useful recompiles**: {missed(F):.0f}% of them on `ibm_fez` and {missed(T):.0f}% on the two tuning chips.",
    f"**The pass depends on age.** The pass mark covers circuits {AGE} days old. At {OLDEST} days the average gain was "
    f"{-final['tables'][OLDEST]['all']['rule_minus_always']['average_gain']['value']:.2f} points below always recompiling, "
    "which would have missed the same mark.",
    "**`ibm_fez` was not fully unseen.** It was used for v1's final test and in earlier project tests. The strongest test will be data "
    "published after the lock.",
    "**Nothing here ran on a quantum computer.** Success is simulated from published error rates, which leave out effects such as "
    "crosstalk. A 2026 hardware study found that differences in calibration scores matched the sign of the measured benefit in only "
    "9 of 18 comparisons ([Vishwakarma](https://doi.org/10.1088/2058-9565/aeb8eb)). It did not test this rule.",
    f"**The circuits are small**: {len(final['circuits'])} benchmarks with 3 to 8 qubits, compiled with Qiskit level 3 and one seed."]

README_RESULT = f"""{HEADLINE} "Hurt" means that recompiling lost more than 1 point of success, and "helped" means that it gained more than 1. One point is one correct result in every 100 runs.

{markdown(F)}

Brackets are 95% ranges. "Perfect choice" knows the next day's data, so nobody can reach it. All of this is replayed from real IBM calibration data.

{MARK}

**Read these before quoting the results**

""" + "\n".join(f"- {x}" for x in LIMITS)

q, m, h, t = (board["table"][k]["0"]["gain"] for k in ("qiskit", "mapomatic", "history", "tket"))
README_BOARD = (f"Using error data matters most: on a new circuit, Qiskit gains {q:.1f} points with it. mapomatic ({m:.1f}) and re-placing on "
                f"14-day history ({h:.1f}) are about the same, so the history shows no clear advantage there. tket gains {t:.1f}, with "
                "settings that tket users have not reviewed yet.")

LAUNCH = f"""- {HEADLINE.replace('`', '')}
- {MARK}
- {LIMITS[0]}
- On the two tuning chips, over {T['decisions']} decisions, the rule hurt in {T['policies']['rule']['hurt']['value']:.1f}% and always recompiling in {T['policies']['always']['hurt']['value']:.1f}%. Its average gain differs by {gap(T)}.
- Scoreboard: {README_BOARD}
- v1's results have not changed."""

PREPRINT = f"""# Can recent chip history tell you when recompiling a quantum circuit will help, and when it will hurt?

*Draft for ShelfLife 0.2. Not peer reviewed. Every number is generated from the files in `results/` by `experiments/build_text.py`.*

## Abstract

A compiled quantum circuit is tied to certain qubits, and their quality changes daily. The usual advice is to recompile on the newest calibration data. We ask when that helps and when it hurts. We replay ten months of published calibration data for three 156-qubit IBM processors and compare each fresh compilation with one made {AGE} days earlier, on the rates published the next day. On two tuning processors, always recompiling gained more than one point of simulated success in {T['policies']['always']['helped']['value']:.1f}% of {T['decisions']} decisions and lost more than one point in {T['policies']['always']['hurt']['value']:.1f}%. A fixed rule recompiles only if the 14-day median error rates favour it by more than half a point. We locked it with a pass mark and tested it once on a third processor. There it hurt in {V['hurt_rule']:.1f}% of {F['decisions']} decisions, against {V['hurt_always']:.1f}%. Its average gain was {AVERAGE['rule']:.2f} points against {AVERAGE['always']:.2f}, so the test {RESULT} with little to spare. The rule reduces harm. We found no evidence that it raises the average gain. All results are simulated from published data, and no circuit ran on hardware.

## 1. Question

Calibration-aware compilers choose qubits using the latest reported error rates. Those readings are noisy and drift. A fresh compilation can chase a lucky reading and leave a set of qubits that was better all along. The practical question is a daily one: keep the compiled circuit, or recompile it?

## 2. Method

**Data.** The Qiskit Calibration Drift dataset logs published properties of IBM processors. We condense it to the last value visible at each midnight UTC, from 1 February to 14 December 2026. A decision on a day sees nothing published later. A test scrambles all later data and checks that no decision changes.

**Decisions.** Every 7 days we compile {len(final['circuits'])} benchmark circuits with 3 to 8 qubits (GHZ, Bernstein-Vazirani, Grover and QFT round trips) with Qiskit 2.6.3 at level 3, a fixed seed and that day's error rates. We compare each with the version compiled 7, 14 and 28 days earlier. MQT QCEC proved every compiled circuit equal to its original.

**The rule.** The score of a circuit is the product of one minus the error rate over its gates and readouts, using the median rate of the last {locked['rule']['window_days']} days. A part that is missing on the day counts as broken. The rule answers RECOMPILE if the new score is higher by more than {locked['rule']['margin']}, KEEP if it is not higher, and NOT SURE in between. NOT SURE counts as keep.

**Truth.** The true gain is the difference in simulated success on the rates published the next day, by exact density-matrix simulation. If a processor published nothing new that day, its last published values are used. A recompile helped if it gained more than one point and hurt if it lost more than one.

**Policies.** We compare always, never, today's data only, random choice at the rule's own rate, the rule, and a perfect choice that knows the next day.

**Uncertainty.** Ranges are 95% intervals from a bootstrap over 4-week blocks of days within each processor.

## 3. Results on the tuning processors

`ibm_kingston` and `ibm_marrakesh`, circuits {AGE} days old, {T['decisions']} decisions:

{markdown(T)}

The rule's average gain differs from always recompiling by {gap(T)}. It skips {missed(T):.0f}% of the useful recompiles. Results by circuit, by processor and for other ages are in `results/decide_tuning.json`.

## 4. The locked test

The code, measures and pass mark were committed under the Git tag `decide-locked`. The test then ran once on `ibm_fez`. The rule had to hurt at most half as often as always recompiling, and to gain on average no more than 0.25 points less.

{markdown(F)}

The test {RESULT}. The second condition was met by a narrow margin: {BELOW:.2f} points below, where 0.25 was allowed. At {OLDEST} days, which the pass mark does not cover, the gap was {-final['tables'][OLDEST]['all']['rule_minus_always']['average_gain']['value']:.2f} points.

## 5. Compilers over time

We also compiled every {board['compile_every_days']} days with five methods and scored each result for {max(board['ages'])} days. {README_BOARD} The history is therefore more useful for deciding when to change a circuit than for choosing its qubits, as far as these data show.

## 6. Limits

""" + "\n".join(f"- {x}" for x in LIMITS) + f"""
- The published numbers come from Linux. On Windows, Qiskit chooses a different circuit in a few cases, which moves some numbers by up to about 0.3.
- Decisions in the same weeks share the same drift, so the {F['decisions']} decisions are far from independent. The block bootstrap allows for this only roughly.

## 7. Related work

That history predicts the next day's error rates better than the latest reading was shown before us by Ruchi Thareja's [quantum-calibration-forecast](https://github.com/ruchi-thareja/quantum-calibration-forecast), on IBM Heron processors. We ask what this means for the decision to recompile.

Aishwarya Vishwakarma's [When does calibration-aware compilation transfer to quantum hardware?](https://doi.org/10.1088/2058-9565/aeb8eb) (Quantum Science and Technology, 2026) gives evidence from real hardware. In 18 comparisons, refreshing a stale mapping gave 9 clear gains and 5 clear losses, with a median gain of 0.72 points. Calibration scores did not predict the benefit: their sign agreed in 9 of 18. That study did not test our rule. It is a reason to doubt that rules based on scores, ours included, carry over to hardware.

Huo and colleagues ([2507.01195](https://arxiv.org/abs/2507.01195)) found on IBM's 127-qubit processors that circuits compiled once can be reused across calibration cycles without a significant loss in fidelity.

[mapomatic](https://github.com/qiskit-community/mapomatic) and Qiskit's own layout passes choose qubits by the same kind of score. ShelfLife's first study, on how long found improvements last, is in [preprint-v1.md](preprint-v1.md).

## 8. Reproduce

```
uv sync
uv run python experiments/decide_test.py                  # section 3; overwrites results/decide_tuning.json
uv run --group bench python experiments/scoreboard.py     # section 5; overwrites results/scoreboard.json
```

The final run refuses to run twice.
"""


def fill(text, name, body):
    out, n = re.subn(rf"(<!-- generated: {name} -->\n)(?:.*?\n)?(<!-- end: {name} -->)", lambda m: f"{m[1]}{body}\n{m[2]}", text, flags=re.S)
    if n != 1:
        raise SystemExit(f"expected one block called {name}")
    return out


def render():
    """Every generated text, as {path: content}."""
    readme, launch = ROOT / "README.md", ROOT / "docs" / "launch.md"
    text = fill(readme.read_text(encoding="utf-8"), "result", README_RESULT)
    return {readme: fill(text, "scoreboard", README_BOARD),
            launch: fill(launch.read_text(encoding="utf-8"), "facts", LAUNCH),
            ROOT / "docs" / "preprint.md": PREPRINT}


if __name__ == "__main__":
    for path, text in render().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(ROOT))
