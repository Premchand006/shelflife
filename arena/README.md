# The Arena

Write one small function that decides when to recompile a quantum circuit. The Arena scores it on real chip history and ranks it against this project's own rule.

You need Python 3.12 or newer. There is nothing to install, and you need to know nothing about quantum computing.

## From clone to a scored entry

1. Fork the repository on GitHub, then get your copy:
   ```
   git clone https://github.com/<your-name>/shelflife
   cd shelflife
   ```
2. Copy a starter. Use only `a-z`, `0-9` and `_` in the name:
   ```
   cp arena/players/today.py arena/players/my_player.py
   ```
3. Change `decide` in `arena/players/my_player.py`.
4. Score it:
   ```
   python arena/score.py my_player
   ```
5. Commit that one file on a new branch and open a pull request. GitHub scores it again and shows the table.

## What your function gets

```python
def decide(history, old, new) -> bool:
    return True   # True means recompile, False means keep
```

`old` is the circuit compiled 14 days ago. `new` is the same circuit compiled today. Each says how often it uses each part of the chip:

```python
{"cz": {"12-13": 7}, "sx": {"12": 5, "13": 2}, "measure": {"12": 1, "13": 1}}
```

`history` has 14 days of published error rates, oldest first, for every part that either circuit uses. The last value is today's.

```python
{"cz":          {"12-13": [0.0021, 0.0023, ...]},   # two-qubit gate on a link
 "sx":          {"12": [0.0002, 0.0002, ...]},      # one-qubit gate
 "read_0_as_1": {"12": [0.004, 0.005, ...]},        # reading a 0 as a 1
 "read_1_as_0": {"12": [0.009, 0.011, ...]}}        # reading a 1 as a 0
```

`None` means that the part was reported as broken that day, or had no value yet. Names are text: `"12"` is a qubit and `"12-13"` is a link, smaller number first.

You do not get the chip's name, the date or the answer.

## Rules

- One file, with Python's standard library only. No files, network or other programs.
- All decisions together may take 60 seconds.
- Calls come in date order, and each must be answered before the next is sent. You may remember earlier calls.
- A crash, a timeout or any answer other than `True` or `False` scores as "always keep" and is reported.
- Do not look up the answers. Entries are read by a person before they count.

## Scoring

The answer is the change in simulated success on the rates published the **next** day.

| Column | Meaning |
| --- | --- |
| Average gain | Mean change over all decisions, counting 0 when you keep. This sets the rank |
| Helped | Share of decisions where you recompiled and gained more than 1 point |
| Hurt | Share of decisions where you recompiled and lost more than 1 point |
| Recompiles | How often you recompiled |

Everything is replayed from real IBM calibration data. Nothing here runs on a quantum computer.

## Seasons

- **Practice, not ranked.** The 960 decisions behind this project's tuning results. Its answers are public in this repository, so a good practice score proves little.
- **Season 1.** Scored on data for April 2027, which does not exist yet. Entries close on 31 March 2027. Nobody can know the answers in advance.

## A prompt for coding agents

Paste this into your agent. Read and test what it writes before you enter it.

```
Read arena/README.md and arena/players/history_rule.py in this repository.
Write one new file, arena/players/<name>.py, with a function decide(history, old, new) -> bool
that chooses when to recompile. Use only Python's standard library. Handle None values.
Do not read any other file at run time, and do not use the answers in arena/seasons/ or results/
to fit constants to single cases.
Score it with: python arena/score.py <name>
Explain in the file's docstring, in plain English, why the rule should also work on new data.
Change no other file.
```

## For maintainers

- In the repository settings, require approval for workflow runs from first-time contributors. Read the player file before you approve a run.
- The workflow uses `pull_request`, never `pull_request_target`. It has no secrets and a read-only token. The scoring code comes from the base branch, and the player runs in a container without a network.
- `python arena/score.py` on your own computer uses a simple guard, not a full sandbox. Read a stranger's file before you run it, or use `--container` with Docker. The first time, it tells you which image to pull.
- Build a season when its data is complete:
  ```
  uv run shelflife fetch --latest
  uv run python arena/new_season.py --from 2027-04-01 --to 2027-04-30 --name season_1
  python arena/score.py --season season_1
  ```
  It refuses dates that are not fully published, and leaves out decisions whose next day brought no new data. If a chip has stopped publishing, choose the other with `--chip`.
