"""The single final run on the unseen chip, ibm_fez.

It starts only if the rules are committed under the Git tag `rules-locked-2` and nothing
that affects results has changed since, and it refuses to run twice. `--reproduce`
repeats the same computation into runs/ and compares it with the saved rows.

History: the first attempt, under the tag `rules-locked`, stopped after 3 minutes when
Qiskit's router crashed. It saved and displayed no results. `rules-locked-2` adds only the
handling of that crash; measures, thresholds, seeds and data are unchanged.
"""
import json
import subprocess
import sys
from pathlib import Path

from common import grid, run_jobs
from shelflife.chip import ROOT, SEALED_CHIP

TAG, ROWS = "rules-locked-2", ROOT / "results" / "final_rows.json"
GUARDED = ["src/shelflife", "experiments/final.py", "experiments/common.py", "results/locked.json",
           "results/lifetimes.json", "data/processed/daily.parquet", "uv.lock"]


def rules_are_locked() -> bool:
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    if git("rev-parse", "--verify", f"refs/tags/{TAG}").returncode:
        return False
    return git("diff", "--quiet", TAG, "--", *GUARDED).returncode == 0


if __name__ == "__main__":
    again = "--reproduce" in sys.argv
    if not again:
        if ROWS.exists():
            raise SystemExit("The final run has already been done. Use --reproduce to repeat it.")
        if not rules_are_locked():
            raise SystemExit(f"Commit the rules and tag them `{TAG}` first; guarded files must match the tag.")
    locked = json.loads((ROOT / "results" / "locked.json").read_text())
    jobs = [(s, locked["variants"], None)
            for s in grid([SEALED_CHIP], locked["searches"], seed0=locked["seed0"], unseal=True)]
    merged = run_jobs(jobs)
    keep = ("task", "day", "seed", "budget", "claim", "tries", "twin_gain", "published_gain",
            "true_window_gain", "true_issue_gain", "real", "rival_window_gain",
            "rival_real", "finalist", "approved", "lower_bound", "measured",
            "issue_day", "recheck", "shot_recheck", "promise", "overstated", "lifetime", "variant")
    rows = [{k: round(r[k], 6) if isinstance(r[k], float) else r[k] for k in keep if k in r}
            for part in merged.values() for r in part]
    out = ROOT / "runs" / "final_rows.json" if again else ROWS
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows))
    print(len(rows), "claims saved to", out.relative_to(ROOT))
    if again:
        same = json.loads(ROWS.read_text()) == rows
        print("identical to the saved final run" if same else "DIFFERS from the saved final run")
        sys.exit(not same)
