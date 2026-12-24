# ShelfLife

ShelfLife finds better versions of a quantum circuit, tries to prove itself wrong, and puts an expiry date on every gain it trusts. It runs on a laptop, on a simulated chip driven by real IBM calibration history.

## Results

The rules were locked under a Git tag, then run once on `ibm_fez`, a chip held back from tuning.

| Method (same shot budget) | Approved | False claims | Real wins kept |
| --- | --- | --- | --- |
| Trust today's published data | 30 | 93% | 2% |
| Published data, 3 daily rechecks | 9 | 78% | 2% |
| Daily retests, over 1 point every day | 54 | 6% (0–17%) | 60% (36–75%) |
| **ShelfLife** | **43** | **0%** (0–18%) | **52%** (32–65%) |

95% of certificates were still true at their 2-day expiry date (87–100%; target 90%). Brackets are 95% intervals. They are wide because the 43 approvals came from 18 of 149 searches.

**Read these before quoting the results**

- Simple daily retests came close to ShelfLife and kept slightly more real wins. ShelfLife's advantage is a designed error limit: in 200 worlds with no real gain it issued 0 certificates, while the retest rule was fooled in 3.
- The main results use evolutionary search **without** the language model. Six Claude Haiku 5.5 searches found similar gains, which is too few to tell whether it helps.
- The Skeptic beat random test choice, but not the simpler option of giving all shots to the Judge.
- Everything is simulated. Hidden faults are sized to match the average error seen on real chips.
- `ibm_fez` history was used in earlier, separate project tests.
- The Judge's drift argument is our own and is unreviewed. See [docs/statistics.md](docs/statistics.md).

## Run it

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the pinned packages.

```
uv sync
uv run shelflife demo         # follow 40 searches and their certificates, about 1 minute
uv run shelflife dashboard    # open the dashboard
uv run shelflife run --circuit qft-5 --day 100
uv run shelflife reproduce    # rebuild every table from saved data, about 5 minutes
uv run pytest
```

Daily calibration data is included. `uv run shelflife fetch` rebuilds it from the original 125 MB file, checked against a fixed hash.

### Using Claude

Add `--llm` to `shelflife run`. It calls Claude Haiku 5.5 through Claude Code and uses your Claude plan's limits, about 11 calls per search. If you hit a limit, run the same command later and it continues. Every reply is saved in `results/llm_replies`.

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

## Data and credit

- Chip history: [Qiskit Calibration Drift](https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift), CC BY 4.0. `data/processed/daily.parquet` is a condensed copy: daily values, T1/T2 units corrected, and no sunspot column.
- Average simulator error: [qbench](https://github.com/asif-saad/qbench) by Asif Mohammed Saad, data CC BY 4.0.
- Ideas we build on are credited in [docs/statistics.md](docs/statistics.md#prior-work).
