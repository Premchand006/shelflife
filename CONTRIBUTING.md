# Contributing to ShelfLife

Bug reports, questions, reviews of the statistics and pull requests are all welcome. You do not need a quantum computer or an API key.

## Set up

Install [uv](https://docs.astral.sh/uv/), fork the repository, then:

```
git clone https://github.com/<your-name>/shelflife
cd shelflife
uv sync
uv run pytest
```

The tests take a few minutes. Calibration data is included.

## Using AI tools

AI help is welcome. You must run and test your change, understand it, and be able to explain it in review. Say in the pull request if an AI tool wrote a large part of it.

Issues labelled "good first issue" are kept for people who are learning. Please do not send an agent to solve them.

## Good places to start

- Issues labelled [good first issue](https://github.com/Premchand006/shelflife/labels/good%20first%20issue) or [help wanted](https://github.com/Premchand006/shelflife/labels/help%20wanted).
- **Review the statistics.** The argument in [docs/statistics.md](docs/statistics.md) has had no expert review. Finding a mistake is as useful as adding a feature.
- **Enter the Arena.** Write one small function. [arena/README.md](arena/README.md) has five steps.
- **Add a benchmark circuit.** [Issue 4](https://github.com/Premchand006/shelflife/issues/4) explains how to do it without changing the published experiments.
- **Improve the noise model** in `src/shelflife/noise.py` and `src/shelflife/world.py`.

## Rules that protect the results

1. **Nothing the agent uses may read the future or the hidden truth.** Only `evaluate.py` sees the true gain.
2. **Only plain code approves a claim.** Language model text must never affect a verdict.
3. **`ibm_fez` is the locked test chip.** Do not tune on it. Use `ibm_marrakesh` and `ibm_kingston`.
4. **Do not edit published results by hand.** `uv run shelflife reproduce` rebuilds them in about 5 minutes. If your change moves a number, say so in the pull request.
5. **Leave the tags `rules-locked`, `rules-locked-2` and `decide-locked` alone**, and the files that `decide-locked` protects: `decide.py`, `decide_test.py` and `decide_locked.json`. They record what was fixed before each final run.

The pages and every measured number in the README are generated. Change the script, then run it:

```
uv run python experiments/build_text.py         # numbers in README.md, docs/preprint.md and docs/launch.md
uv run python experiments/build_site.py         # docs/index.html
uv run python experiments/build_scoreboard.py   # docs/scoreboard.html
```

## Pull requests

Keep each one to a single topic, add a test for new behaviour and explain why the change is needed. For a large change, open an issue first so we can agree on the approach.

By contributing you agree that your work is released under the [MIT licence](LICENSE), and to follow the [code of conduct](CODE_OF_CONDUCT.md).
