# ShelfLife: keep your compiled quantum circuit, or recompile it today?

[![Tests](https://github.com/Premchand006/shelflife/actions/workflows/tests.yml/badge.svg)](https://github.com/Premchand006/shelflife/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-0b7fab.svg)](LICENSE)
[![Python 3.12 | 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-0b7fab.svg)](pyproject.toml)
[![Contributions welcome](https://img.shields.io/badge/contributions-welcome-c2571a.svg)](CONTRIBUTING.md)

A compiled quantum circuit is tied to certain qubits, and their quality changes daily. ShelfLife looks at the last 14 days of IBM calibration data and answers **KEEP**, **RECOMPILE** or **NOT SURE**, with one sentence that says why.

It runs on a laptop. You need no quantum computer, no IBM account and no API key.

[Project page](https://premchand006.github.io/shelflife/) · [Play the game](https://premchand006.github.io/shelflife/play/) · [Arena](arena/README.md) · [Scoreboard](https://premchand006.github.io/shelflife/scoreboard.html) · [Paper draft](docs/preprint.md) · [Glossary](docs/glossary.md)

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```
git clone https://github.com/Premchand006/shelflife
cd shelflife
uv sync
```

Then try it on a sample circuit:

```
uv run shelflife save examples/grover-5.qasm --chip ibm_kingston --day 200 -o my.shelf
uv run shelflife check my.shelf --day 214
```

`save` compiles your circuit and proves that the result does the same job. `check` compiles it again for the later day, compares the two and answers. The `.shelf` file is a zip, and your compiled circuit is `compiled.qpy` inside it.

For today's chip, get the newest data first and leave out `--day`:

```
uv run shelflife fetch --latest
uv run shelflife save my_circuit.qasm --chip ibm_kingston -o my.shelf
```

It reads OpenQASM 2, OpenQASM 3 (with the extra package `qiskit-qasm3-import`) and QPY. The chips are `ibm_kingston`, `ibm_marrakesh` and `ibm_fez`. In the data checked on 27 December 2026, `ibm_marrakesh` had published nothing new since 15 December.

| Command | What it does |
| --- | --- |
| `shelflife check my.shelf --json` | Print the answer as JSON |
| `shelflife check my.shelf --out new.shelf` | Save the version compiled for that day |
| `shelflife check my.shelf --badge freshness.json` | Write a README badge file |

A [GitHub Action](docs/action.md) can run the check every week.

## Does the rule work?

<!-- generated: result -->
On `ibm_fez`, with circuits 14 days old, the rule hurt in 3.1% of 480 decisions. Always recompiling hurt in 16.5%. "Hurt" means that recompiling lost more than 1 point of success, and "helped" means that it gained more than 1. One point is one correct result in every 100 runs.

| Policy | Recompiles | Helped | Hurt | Average gain, points |
| --- | --- | --- | --- | --- |
| Always recompile | 100% | 27.5% (20 to 35) | 16.5% (12 to 23) | +0.77 (+0.17 to +1.38) |
| Recompile if today's data says so | 89% | 27.5% (20 to 35) | 16.0% (12 to 23) | +0.78 (+0.17 to +1.39) |
| Random, as often as this rule | 20% | 5.6% (4 to 7) | 3.3% (2 to 5) | +0.16 (+0.04 to +0.29) |
| Never recompile | 0% | 0% | 0% | 0 |
| **This rule** | **20%** | **11.7% (8 to 15)** | **3.1% (1 to 5)** | **+0.53 (+0.24 to +0.89)** |
| Perfect choice | 54% | 27.5% (20 to 35) | 0% | +1.48 (+1.05 to +1.95) |

Brackets are 95% ranges. "Perfect choice" knows the next day's data, so nobody can reach it. All of this is replayed from real IBM calibration data.

The rule and its pass mark were fixed first, then tested once. The test passed. It was close. The rule had to hurt at most half as often as always recompiling, and gain on average no more than 0.25 points less. It gained 0.24 points less: 0.53 against 0.77.

**Read these before quoting the results**

- **The rule avoids harm. It does not raise the average gain.** Its average on `ibm_fez` differs from always recompiling by -0.24 points (95% range -0.76 to +0.22). If recompiling is free and only the average matters to you, always recompile.
- **It skips useful recompiles**: 58% of them on `ibm_fez` and 53% on the two tuning chips.
- **The pass depends on age.** The pass mark covers circuits 14 days old. At 28 days the average gain was 0.27 points below always recompiling, which would have missed the same mark.
- **`ibm_fez` was not fully unseen.** It was used for v1's final test and in earlier project tests. The strongest test will be data published after the lock.
- **Nothing here ran on a quantum computer.** Success is simulated from published error rates, which leave out effects such as crosstalk. A 2026 hardware study found that differences in calibration scores matched the sign of the measured benefit in only 9 of 18 comparisons ([Vishwakarma](https://doi.org/10.1088/2058-9565/aeb8eb)). It did not test this rule.
- **The circuits are small**: 12 benchmarks with 3 to 8 qubits, compiled with Qiskit level 3 and one seed.
<!-- end: result -->

## Play, compete, compare

**[The game](https://premchand006.github.io/shelflife/play/).** Ten real cases: keep or recompile? See if you can beat the rule.

**[The Arena](arena/README.md).** Write one small Python function that makes the choice, and see where it ranks. There is nothing to install. Season 1 is scored on April 2027 data, so entries close on 31 March 2027.

**[The scoreboard](https://premchand006.github.io/shelflife/scoreboard.html).** Five ways to compile the same circuits, scored for four weeks.

<!-- generated: scoreboard -->
Using error data matters most: on a new circuit, Qiskit gains 11.7 points with it. mapomatic (11.7) and re-placing on 14-day history (11.6) are about the same, so the history shows no clear advantage there. tket gains 7.2, with settings that tket users have not reviewed yet.
<!-- end: scoreboard -->

## Version 1: improvements with an expiry date

ShelfLife began as a search for better qubit layouts and circuit versions than Qiskit's own. It tries to prove each gain wrong on fresh data, and puts an **expiry date** on the ones it trusts. All of it still works.

### Why gains need an expiry date

A quantum chip's error rates change every day. A circuit that looks better on today's calibration data may just be lucky, or may stop being better when the chip drifts. In the IBM history we replayed, 55% of claimed layout gains did not hold 5 to 10 days later.

ShelfLife handles this in four steps:

1. **Search.** Compile 200 versions of a circuit and prove that each still does the same job.
2. **Doubt.** Spend test shots where they are most likely to disprove a gain.
3. **Judge.** Run the old and new circuits side by side on fresh data. The bar rises with every version tried.
4. **Date.** Forecast how long the gain will last, then retest daily to renew or cancel it.

```
uv run shelflife demo         # see 19 saved certificates and how each one ended
uv run shelflife dashboard    # open the dashboard
```

| Command | What it does |
| --- | --- |
| `uv run shelflife run --chip ibm_kingston --circuit qft-5 --day 193 --seed 30013` | Search for and certify one circuit. Many searches find no gain and issue nothing |
| `uv run shelflife show <file>` | Explain a saved certificate |
| `uv run shelflife demo --full` | Run the 40 demo searches again, a few minutes. Writes to `runs/` |
| `uv run shelflife reproduce` | Rebuild the published v1 tables from saved data, about 5 minutes |
| `uv run shelflife fetch` | Rebuild the pinned daily data from the original 125 MB file, checked against a fixed hash |

### Results of version 1

The rules were locked under a Git tag, then run once on `ibm_fez`, a chip held back from tuning.

| Method (same shot budget) | Approved | False claims | Real wins kept |
| --- | --- | --- | --- |
| Trust today's published data | 30 | 93% | 2% |
| Published data, 3 daily rechecks | 9 | 78% | 2% |
| Daily retests, over 1 point every day | 54 | 6% (0–17%) | 60% (36–75%) |
| **ShelfLife** | **43** | **0%** (0–18%) | **52%** (32–65%) |

95% of certificates were still true at their 2-day expiry date (87–100%; target 90%). Brackets are 95% intervals. They are wide because the 43 approvals came from 18 of 149 searches. Those searches fall in only 10 two-week blocks. Counting blocks instead, the range for ShelfLife's false claims is 0–31%.

**Read these before quoting the v1 results**

- Simple daily retests came close to ShelfLife and kept slightly more real wins. ShelfLife's advantage is a designed error limit, which the retest rule lacks. In 200 worlds with no real gain it issued 0 certificates and the retest rule was fooled in 3, a difference small enough to be chance (p = 0.25).
- The error limit is an average over searches. It does not limit the false share of all approvals pooled together.
- The 2-day expiry date is uncertain. It rests on 31 tuning searches. If each `ibm_fez` search counts equally, 89% were still true at expiry, just under the target.
- The main results use evolutionary search **without** the language model. Six Claude Haiku 5.5 searches found similar gains, which is too few to tell whether it helps.
- The Skeptic beat random test choice, but not the simpler option of giving all shots to the Judge.
- Everything is simulated. Hidden faults are sized to match the average error seen on real chips.
- `ibm_fez` history was used in earlier, separate project tests.
- The Judge's drift argument is our own, and no expert has reviewed it. See [docs/statistics.md](docs/statistics.md).

### Optional: language model search

By default ShelfLife searches by evolution and calls no model. Add `--llm` to `shelflife run` to let Claude Haiku 5.5 suggest circuits and choose tests. It never approves a claim.

It runs through Claude Code and uses your Claude plan's limits, about 11 calls per search. If you hit a limit, run the same command later and it continues. Every reply is saved in `results/llm_replies`.

`ANTHROPIC_API_KEY` is deliberately ignored, so a stray key is never billed. To use the paid backup, set `SHELFLIFE_API_KEY` and `SHELFLIFE_USE_API=1`. Estimated spending is capped at $5. If Claude Code is not found, set `SHELFLIFE_CLAUDE` to its path.

## How the code is organised

| File in `src/shelflife` | Job |
| --- | --- |
| `decide.py` | The keep-or-recompile rule |
| `bundle.py`, `fetch.py` | `save`, `check`, the badge and chip data |
| `action.py` | What the GitHub Action runs |
| `chip.py` | Chip history, replayed so the agent cannot read the future |
| `world.py`, `noise.py` | ShelfBench: hidden faults and paid tests |
| `circuits.py` | Benchmark circuits, compiling, same-job proof |
| `explorer.py`, `twins.py` | Proposing versions and scoring them on three noise models |
| `skeptic.py` | Choosing tests that could disprove a claim |
| `judge.py`, `expiry.py` | Approval and expiry dates, with no LLM input |
| `certificate.py`, `watch.py` | Certificates, retests, renewal and cancellation |
| `pipeline.py`, `llm.py` | The agent, checkpoints and saved replies |
| `evaluate.py` | Scoring against the hidden truth; never used by the agent |

Other folders: `experiments/` holds the studies and page builders, `arena/` the leaderboard, `results/` every published number and `examples/` a sample circuit. `uv run pytest` runs the tests.

Built with Qiskit, Qiskit Aer, MQT QCEC, LangGraph, DuckDB and Streamlit.

## Contributing

Contributions are welcome, from new benchmark circuits to a review of the statistics. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/Premchand006/shelflife/labels/good%20first%20issue), or ask in [Discussions](https://github.com/Premchand006/shelflife/discussions).

## Data, credit and licence

- Chip history: [Qiskit Calibration Drift](https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift), CC BY 4.0. `data/processed/daily.parquet` is a condensed copy: daily values, T1/T2 units corrected, and no sunspot column. It stays under CC BY 4.0.
- Average simulator error: [qbench](https://github.com/asif-saad/qbench) by Asif Mohammed Saad, data CC BY 4.0.
- Earlier work on this question: [quantum-calibration-forecast](https://github.com/ruchi-thareja/quantum-calibration-forecast) by Ruchi Thareja showed that history predicts error rates better than the latest reading. [Vishwakarma](https://doi.org/10.1088/2058-9565/aeb8eb) measured recompiling on real hardware. [Huo and colleagues](https://arxiv.org/abs/2507.01195) found that old compiled circuits can often be reused safely. The [paper draft](docs/preprint.md) says how ShelfLife differs.
- Ideas behind version 1 are credited in [docs/statistics.md](docs/statistics.md#prior-work).

The code is released under the [MIT licence](LICENSE). To cite ShelfLife, use [CITATION.cff](CITATION.cff). This is an independent project, not affiliated with IBM or Anthropic.
