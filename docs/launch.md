# Launch notes for 0.2.0

Facts and links only. The posts themselves are for Premchand to write.

## Facts

<!-- generated: facts -->
- On ibm_fez, with circuits 14 days old, the rule hurt in 3.1% of 480 decisions. Always recompiling hurt in 16.5%.
- The rule and its pass mark were fixed first, then tested once. The test passed. It was close. The rule had to hurt at most half as often as always recompiling, and gain on average no more than 0.25 points less. It gained 0.24 points less: 0.53 against 0.77.
- **The rule avoids harm. It does not raise the average gain.** Its average on `ibm_fez` differs from always recompiling by -0.24 points (95% range -0.76 to +0.22). If recompiling is free and only the average matters to you, always recompile.
- On the two tuning chips, over 960 decisions, the rule hurt in 2.2% and always recompiling in 21.2%. Its average gain differs by +0.11 points (95% range -0.30 to +0.51).
- Scoreboard: Using error data matters most: on a new circuit, Qiskit gains 11.7 points with it. mapomatic (11.7) and re-placing on 14-day history (11.6) are about the same, so the history shows no clear advantage there. tket gains 7.2, with settings that tket users have not reviewed yet.
- v1's results have not changed.
<!-- end: facts -->

## Say it this way

- "Replayed from real IBM calibration data", never "tested on a quantum computer".
- "The rule avoids harm", never "the rule gives better results".
- Say that the locked test passed narrowly, and that `ibm_fez` was not fully unseen.
- The hardware study by Vishwakarma did not test this rule, and its results are a reason for caution.

## Links

| What | Where |
| --- | --- |
| Project page | https://premchand006.github.io/shelflife/ |
| Game | https://premchand006.github.io/shelflife/play/ |
| Scoreboard | https://premchand006.github.io/shelflife/scoreboard.html |
| Arena guide | https://github.com/Premchand006/shelflife/tree/main/arena |
| Paper draft | https://github.com/Premchand006/shelflife/blob/main/docs/preprint.md |
| Data | https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift |

## Dates

- Arena entries for Season 1 close on 31 March 2027. It is scored on April 2027 data.

## Before posting

- Push the branch and the tag `decide-locked`, merge, and check that the project page shows the new version.
- Create the tag `v0.2.0`. The workflow in [action.md](action.md) refers to it. Set the release date in `CHANGELOG.md` and `CITATION.cff`.
- Require approval for workflow runs from first-time contributors.
- Create the issues in [issues/](issues/).
- Ask tket users to review the settings in `experiments/scoreboard.py`.
