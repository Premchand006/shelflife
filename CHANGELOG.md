# Changelog

## 0.2.0 (28 December 2026)

One question: keep a compiled circuit, or recompile it today?

- `shelflife save` and `shelflife check` answer KEEP, RECOMPILE or NOT SURE for your own circuit.
- `shelflife fetch --latest` gets the newest chip data and keeps it apart from the pinned file.
- The project page answers common questions, and `docs/llms.txt` gives the same facts as plain text.
- The rule was locked under the tag `decide-locked`, then tested once on `ibm_fez`. It passed narrowly. See the README for the result and its limits.
- A README badge and a GitHub Action.
- A compiler scoreboard, a browser game and the Arena, a leaderboard for small decision functions.
- `shelflife demo` now shows saved results at once. `demo --full` runs the searches again and writes to `runs/`.
- Warnings from the proof tool are hidden. `--verbose` shows them.
- The README's example command for version 1 now names the seed that issues certificates.
- Version 1's published results have not changed.

## 0.1.0 (25 December 2026)

First public release.

- ShelfBench: a simulated chip with hidden faults, driven by real IBM calibration history.
- Search, same-job proof, noise-model scoring, sceptic, Judge and expiry watch.
- Command line, dashboard and project page.
- Final results on `ibm_fez`, with one command to rebuild the published tables.
