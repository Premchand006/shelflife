# ShelfLife: quantum circuit improvements with an expiry date

[![Tests](https://github.com/Premchand006/shelflife/actions/workflows/tests.yml/badge.svg)](https://github.com/Premchand006/shelflife/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-0b7fab.svg)](LICENSE)
[![Python 3.12 | 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-0b7fab.svg)](pyproject.toml)
[![Contributions welcome](https://img.shields.io/badge/contributions-welcome-c2571a.svg)](CONTRIBUTING.md)

ShelfLife is an open-source Python tool for **quantum circuit optimization** on noisy chips. It searches for better qubit layouts and circuit versions than Qiskit's own, tries to prove each gain wrong on fresh data, and puts an **expiry date** on the ones it trusts.

It runs on a laptop, on a simulated chip driven by real IBM calibration history. You need no quantum computer and no API key.

[Project page](https://premchand006.github.io/shelflife/) · [How the Judge works](docs/statistics.md) · [Preprint draft](docs/preprint.md) · [Contribute](CONTRIBUTING.md)

![A dot-matrix "best before" stamp above the words: Quantum circuit improvements with an expiry date](docs/assets/social.png)

## Why gains need an expiry date

A quantum chip's error rates change every day. A circuit that looks better on today's calibration data may just be lucky, or may stop being better when the chip drifts. In the IBM history we replayed, 55% of claimed layout gains did not hold 5 to 10 days later.

ShelfLife handles this in four steps:

1. **Search.** Compile 200 versions of a circuit and prove that each still does the same job.
2. **Doubt.** Spend test shots where they are most likely to disprove a gain.
3. **Judge.** Run the old and new circuits side by side on fresh data. The bar rises with every version tried.
4. **Date.** Forecast how long the gain will last, then retest daily to renew or cancel it.

## Quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the pinned packages.

```
git clone https://github.com/Premchand006/shelflife
cd shelflife
uv sync
uv run shelflife demo         # see 19 saved certificates and how each one ended
uv run shelflife dashboard    # open the dashboard
```

| Command | What it does |
| --- | --- |
| `uv run shelflife run --chip ibm_kingston --circuit qft-5 --day 193 --seed 30013` | Search for and certify one circuit. Many searches find no gain and issue nothing |
| `uv run shelflife demo --full` | Run the 40 demo searches again, a few minutes. Writes to `runs/` |
| `uv run shelflife show <file>` | Explain a saved certificate |
| `uv run shelflife reproduce` | Rebuild the published tables from saved data, about 5 minutes |
| `uv run shelflife fetch` | Rebuild the daily data from the original 125 MB file, checked against a fixed hash |
| `uv run pytest` | Run the tests |

Daily calibration data is included, so `fetch` is optional.

## Results

The rules were locked under a Git tag, then run once on `ibm_fez`, a chip held back from tuning.

| Method (same shot budget) | Approved | False claims | Real wins kept |
| --- | --- | --- | --- |
| Trust today's published data | 30 | 93% | 2% |
| Published data, 3 daily rechecks | 9 | 78% | 2% |
| Daily retests, over 1 point every day | 54 | 6% (0–17%) | 60% (36–75%) |
| **ShelfLife** | **43** | **0%** (0–18%) | **52%** (32–65%) |

95% of certificates were still true at their 2-day expiry date (87–100%; target 90%). Brackets are 95% intervals. They are wide because the 43 approvals came from 18 of 149 searches. Those searches fall in only 10 two-week blocks. Counting blocks instead, the range for ShelfLife's false claims is 0–31%.

**Read these before quoting the results**

- Simple daily retests came close to ShelfLife and kept slightly more real wins. ShelfLife's advantage is a designed error limit, which the retest rule lacks. In 200 worlds with no real gain it issued 0 certificates and the retest rule was fooled in 3, a difference small enough to be chance (p = 0.25).
- The error limit is an average over searches. It does not limit the false share of all approvals pooled together.
- The 2-day expiry date is uncertain. It rests on 31 tuning searches. If each `ibm_fez` search counts equally, 89% were still true at expiry, just under the target.
- The main results use evolutionary search **without** the language model. Six Claude Haiku 5.5 searches found similar gains, which is too few to tell whether it helps.
- The Skeptic beat random test choice, but not the simpler option of giving all shots to the Judge.
- Everything is simulated. Hidden faults are sized to match the average error seen on real chips.
- `ibm_fez` history was used in earlier, separate project tests.
- The Judge's drift argument is our own, and no expert has reviewed it. See [docs/statistics.md](docs/statistics.md).

## Optional: language model search

By default ShelfLife searches by evolution and calls no model. Add `--llm` to `shelflife run` to let Claude Haiku 5.5 suggest circuits and choose tests. It never approves a claim.

It runs through Claude Code and uses your Claude plan's limits, about 11 calls per search. If you hit a limit, run the same command later and it continues. Every reply is saved in `results/llm_replies`.

`ANTHROPIC_API_KEY` is deliberately ignored, so a stray key is never billed. To use the paid backup, set `SHELFLIFE_API_KEY` and `SHELFLIFE_USE_API=1`. Estimated spending is capped at $5. If Claude Code is not found, set `SHELFLIFE_CLAUDE` to its path.

## How the code is organised

| File in `src/shelflife` | Job |
| --- | --- |
| `chip.py` | Chip history, replayed so the agent cannot read the future |
| `world.py`, `noise.py` | ShelfBench: hidden faults and paid tests |
| `circuits.py` | Benchmark circuits, compiling, same-job proof |
| `explorer.py`, `twins.py` | Proposing versions and scoring them on three noise models |
| `skeptic.py` | Choosing tests that could disprove a claim |
| `judge.py`, `expiry.py` | Approval and expiry dates, with no LLM input |
| `certificate.py`, `watch.py` | Certificates, retests, renewal and cancellation |
| `pipeline.py`, `llm.py` | The agent, checkpoints and saved replies |
| `evaluate.py` | Scoring against the hidden truth; never used by the agent |

Built with Qiskit, Qiskit Aer, MQT QCEC, LangGraph, DuckDB and Streamlit.

## Contributing

Contributions are welcome, from new benchmark circuits to a review of the statistics. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/Premchand006/shelflife/labels/good%20first%20issue), or ask in [Discussions](https://github.com/Premchand006/shelflife/discussions).

## Data, credit and licence

- Chip history: [Qiskit Calibration Drift](https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift), CC BY 4.0. `data/processed/daily.parquet` is a condensed copy: daily values, T1/T2 units corrected, and no sunspot column. It stays under CC BY 4.0.
- Average simulator error: [qbench](https://github.com/asif-saad/qbench) by Asif Mohammed Saad, data CC BY 4.0.
- Ideas we build on are credited in [docs/statistics.md](docs/statistics.md#prior-work).

The code is released under the [MIT licence](LICENSE). To cite ShelfLife, use [CITATION.cff](CITATION.cff). This is an independent project, not affiliated with IBM or Anthropic.
