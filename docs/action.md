# Check a compiled circuit every week

This GitHub Action downloads the newest IBM calibration data, checks one `.shelf` file and answers KEEP, RECOMPILE or NOT SURE. It does not run your circuit and needs no IBM account.

The data is republished by [Qiskit Calibration Drift](https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift) (CC BY 4.0). If it is more than 7 days old, the answer is NOT SURE.

## 1. Make a `.shelf` file

```
shelflife fetch --latest
shelflife save my_circuit.qasm --chip ibm_kingston -o my_circuit.shelf
```

Commit `my_circuit.shelf`.

## 2. Add the workflow

Save this as `.github/workflows/shelflife.yml`:

```yaml
name: Keep or recompile

on:
  schedule:
    - cron: "17 6 * * 1" # Mondays, 06:17 UTC
  workflow_dispatch:

permissions:
  contents: read

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v7
      - id: shelf
        uses: Premchand006/shelflife@v0.2.0
        with:
          bundle: my_circuit.shelf
          fail-on-recompile: "false"
      - if: ${{ !cancelled() && steps.shelf.outputs.verdict != '' }}
        env:
          VERDICT: ${{ steps.shelf.outputs.verdict }}
          REASON: ${{ steps.shelf.outputs.reason }}
        run: echo "$VERDICT - $REASON"
```

The answer appears in the job summary. Set `fail-on-recompile` to `"true"` to get GitHub's usual failure email when it is time to recompile.

| Input | Meaning |
| --- | --- |
| `bundle` | Path to the `.shelf` file. Required |
| `fail-on-recompile` | `"true"` fails the job when the answer is RECOMPILE. Default `"false"` |

| Output | Meaning |
| --- | --- |
| `verdict` | `KEEP`, `RECOMPILE` or `NOT SURE` |
| `reason` | One sentence |

Pass outputs through `env`, as above. Do not paste `${{ }}` into a `run` line.

## 3. Add a badge (optional)

The action also writes `freshness.json` in the job's working folder. To show it as a badge, let the job commit that file. Change `contents: read` to `contents: write` and add this step at the end:

```yaml
      - if: ${{ !cancelled() && hashFiles('freshness.json') != '' }} # also when fail-on-recompile stops the job
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add freshness.json
          git diff --cached --quiet || { git commit -m "Update circuit freshness"; git push; }
```

Then put this line in your README, with your own user, repository and branch names:

```
![compiled circuit](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/USER/REPO/main/freshness.json)
```

It shows "fresh", "recompile" or "not sure", with the date. You can write the same file yourself with `shelflife check my_circuit.shelf --badge freshness.json`.
