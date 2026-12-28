# Notes for coding agents

ShelfLife answers one question: keep a compiled quantum circuit, or recompile it today? It replays real IBM calibration data. Nothing here runs on a quantum computer.

## Setup and tests

```
uv sync
uv run pytest                      # the full suite, 1 to 3 minutes
uv run pytest tests/test_chip.py   # one file
```

Data is included. No API key is needed.

## Protected files

Never change, regenerate or delete these:

- `data/processed/daily.parquet`
- Files already in `results/`. New results go in new files.
- `src/shelflife/decide.py`, `experiments/decide_test.py` and `results/decide_locked.json`, which are fixed by the tag `decide-locked`.
- The tags `rules-locked`, `rules-locked-2`, `decide-locked` and `v0.1.0`.

## Rules

1. No decision may use chip data from after its own day.
2. Never tune anything on `ibm_fez`. Use `ibm_kingston` and `ibm_marrakesh`.
3. Plain code makes every decision. Keep or Recompile never calls a language model.
4. Never change a rule, margin or pass mark to make a test pass.
5. Never type a measured number into a page or the README by hand. Generate it, or add a test that compares it with its results file.
6. Write "replayed from real IBM calibration data". Never imply that anything ran on a quantum computer.
7. Keep the pinned versions in `pyproject.toml`. CI must pass on Ubuntu and Windows.
8. Store compiled circuits as QPY. OpenQASM loses the layout, and proofs then fail.
9. Call QCEC with `parallel=False`. The parallel mode has crashed this project.
10. Write plain English: short sentences, no hype.

Generated files: change the script, not the output. `docs/index.html` and `docs/llms.txt` come from `experiments/build_site.py`, `docs/scoreboard.html` from `experiments/build_scoreboard.py`, `docs/play/cases.json` from `experiments/build_game.py`, and `docs/preprint.md` and the marked blocks in `README.md` and `docs/launch.md` from `experiments/build_text.py`.

To write an Arena player, follow [arena/README.md](arena/README.md) and change only your own file.

The person who opens a pull request must have tested it and understand it. Leave issues labelled "good first issue" to people. See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/glossary.md](docs/glossary.md).
