# Can recent chip history tell you when recompiling a quantum circuit will help, and when it will hurt?

*Draft for ShelfLife 0.2. Not peer reviewed. Every number is generated from the files in `results/` by `experiments/build_text.py`.*

## Abstract

A compiled quantum circuit is tied to certain qubits, and their quality changes daily. The usual advice is to recompile on the newest calibration data. We ask when that helps and when it hurts. We replay ten months of published calibration data for three 156-qubit IBM processors and compare each fresh compilation with one made 14 days earlier, on the rates published the next day. On two tuning processors, always recompiling gained more than one point of simulated success in 34.3% of 960 decisions and lost more than one point in 21.2%. A fixed rule recompiles only if the 14-day median error rates favour it by more than half a point. We locked it with a pass mark and tested it once on a third processor. There it hurt in 3.1% of 480 decisions, against 16.5%. Its average gain was 0.53 points against 0.77, so the test passed with little to spare. The rule reduces harm. We found no evidence that it raises the average gain. All results are simulated from published data, and no circuit ran on hardware.

## 1. Question

Calibration-aware compilers choose qubits using the latest reported error rates. Those readings are noisy and drift. A fresh compilation can chase a lucky reading and leave a set of qubits that was better all along. The practical question is a daily one: keep the compiled circuit, or recompile it?

## 2. Method

**Data.** The Qiskit Calibration Drift dataset logs published properties of IBM processors. We condense it to the last value visible at each midnight UTC, from 1 February to 14 December 2026. A decision on a day sees nothing published later. A test scrambles all later data and checks that no decision changes.

**Decisions.** Every 7 days we compile 12 benchmark circuits with 3 to 8 qubits (GHZ, Bernstein-Vazirani, Grover and QFT round trips) with Qiskit 2.6.3 at level 3, a fixed seed and that day's error rates. We compare each with the version compiled 7, 14 and 28 days earlier. MQT QCEC proved every compiled circuit equal to its original.

**The rule.** The score of a circuit is the product of one minus the error rate over its gates and readouts, using the median rate of the last 14 days. A part that is missing on the day counts as broken. The rule answers RECOMPILE if the new score is higher by more than 0.005, KEEP if it is not higher, and NOT SURE in between. NOT SURE counts as keep.

**Truth.** The true gain is the difference in simulated success on the rates published the next day, by exact density-matrix simulation. If a processor published nothing new that day, its last published values are used. A recompile helped if it gained more than one point and hurt if it lost more than one.

**Policies.** We compare always, never, today's data only, random choice at the rule's own rate, the rule, and a perfect choice that knows the next day.

**Uncertainty.** Ranges are 95% intervals from a bootstrap over 4-week blocks of days within each processor.

## 3. Results on the tuning processors

`ibm_kingston` and `ibm_marrakesh`, circuits 14 days old, 960 decisions:

| Policy | Recompiles | Helped | Hurt | Average gain, points |
| --- | --- | --- | --- | --- |
| Always recompile | 100% | 34.3% (30 to 38) | 21.2% (18 to 24) | +0.67 (+0.26 to +1.11) |
| Recompile if today's data says so | 92% | 34.2% (30 to 38) | 20.2% (17 to 24) | +0.71 (+0.29 to +1.15) |
| Random, as often as this rule | 28% | 9.4% (8 to 11) | 5.8% (5 to 7) | +0.18 (+0.07 to +0.30) |
| Never recompile | 0% | 0% | 0% | 0 |
| **This rule** | **28%** | **16.2% (13 to 19)** | **2.2% (1 to 3)** | **+0.77 (+0.48 to +1.12)** |
| Perfect choice | 55% | 34.3% (30 to 38) | 0% | +1.67 (+1.31 to +2.07) |

The rule's average gain differs from always recompiling by +0.11 points (95% range -0.30 to +0.51). It skips 53% of the useful recompiles. Results by circuit, by processor and for other ages are in `results/decide_tuning.json`.

## 4. The locked test

The code, measures and pass mark were committed under the Git tag `decide-locked`. The test then ran once on `ibm_fez`. The rule had to hurt at most half as often as always recompiling, and to gain on average no more than 0.25 points less.

| Policy | Recompiles | Helped | Hurt | Average gain, points |
| --- | --- | --- | --- | --- |
| Always recompile | 100% | 27.5% (20 to 35) | 16.5% (12 to 23) | +0.77 (+0.17 to +1.38) |
| Recompile if today's data says so | 89% | 27.5% (20 to 35) | 16.0% (12 to 23) | +0.78 (+0.17 to +1.39) |
| Random, as often as this rule | 20% | 5.6% (4 to 7) | 3.3% (2 to 5) | +0.16 (+0.04 to +0.29) |
| Never recompile | 0% | 0% | 0% | 0 |
| **This rule** | **20%** | **11.7% (8 to 15)** | **3.1% (1 to 5)** | **+0.53 (+0.24 to +0.89)** |
| Perfect choice | 54% | 27.5% (20 to 35) | 0% | +1.48 (+1.05 to +1.95) |

The test passed. The second condition was met by a narrow margin: 0.24 points below, where 0.25 was allowed. At 28 days, which the pass mark does not cover, the gap was 0.27 points.

## 5. Compilers over time

We also compiled every 14 days with five methods and scored each result for 28 days. Using error data matters most: on a new circuit, Qiskit gains 11.7 points with it. mapomatic (11.7) and re-placing on 14-day history (11.6) are about the same, so the history shows no clear advantage there. tket gains 7.2, with settings that tket users have not reviewed yet. The history is therefore more useful for deciding when to change a circuit than for choosing its qubits, as far as these data show.

## 6. Limits

- **The rule avoids harm. It does not raise the average gain.** Its average on `ibm_fez` differs from always recompiling by -0.24 points (95% range -0.76 to +0.22). If recompiling is free and only the average matters to you, always recompile.
- **It skips useful recompiles**: 58% of them on `ibm_fez` and 53% on the two tuning chips.
- **The pass depends on age.** The pass mark covers circuits 14 days old. At 28 days the average gain was 0.27 points below always recompiling, which would have missed the same mark.
- **`ibm_fez` was not fully unseen.** It was used for v1's final test and in earlier project tests. The strongest test will be data published after the lock.
- **Nothing here ran on a quantum computer.** Success is simulated from published error rates, which leave out effects such as crosstalk. A 2026 hardware study found that differences in calibration scores matched the sign of the measured benefit in only 9 of 18 comparisons ([Vishwakarma](https://doi.org/10.1088/2058-9565/aeb8eb)). It did not test this rule.
- **The circuits are small**: 12 benchmarks with 3 to 8 qubits, compiled with Qiskit level 3 and one seed.
- The published numbers come from Linux. On Windows, Qiskit chooses a different circuit in a few cases, which moves some numbers by up to about 0.3.
- Decisions in the same weeks share the same drift, so the 480 decisions are far from independent. The block bootstrap allows for this only roughly.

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
