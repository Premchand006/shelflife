"""Freeze the expiry data and final-run plan, both learned on the tuning chips only."""
import json

from shelflife.chip import ROOT
from shelflife.expiry import forecast_days, lifetime
from shelflife.pipeline import Settings

rows = [r for r in json.loads((ROOT / "runs" / "compare.json").read_text())["greedy"] if r["approved"]]
share = Settings().promise_share
life = [lifetime(r["follow"], share * r["lower_bound"]) for r in rows]
(ROOT / "results" / "lifetimes.json").write_text(json.dumps(dict(
    source="approved claims from tune.py compare 105, variant greedy, tuning chips only",
    promise_share=share, forecast_days=forecast_days(life), lifetimes=sorted(life),
    claims=[dict(chip=r["chip"], day=r["day"], task=r["task"], lower_bound=round(r["lower_bound"], 5))
            for r in rows]), indent=1))
(ROOT / "results" / "locked.json").write_text(json.dumps(dict(
    chip="ibm_fez", searches=150, seed0=20000,
    variants={"main": {}, "judged_only": {"count_tries": "judged"},
              "small_budget": {"budget": 60_000, "skeptic_tests": 12}},
    primary_variant="main",
    definitions=dict(
        false_claim="average true gain over the claim's own test window is at most 0.01",
        real_win="average true gain over that window is above 0.01, among all shortlisted claims",
        true_at_expiry="true gain stays at or above the promise on every day up to the expiry date",
        rival="same shot budget spread over 3 daily retests of every shortlisted claim; approve if "
              "each day's measured gain is above 0.01, judged on its own 3-day window",
        intervals="bootstrap over 14-day blocks of start dates"),
    targets=dict(false_claims_at_most=0.10, real_wins_kept_at_least=0.40, true_at_expiry_at_least=0.90)),
    indent=1))
print("shelf life:", forecast_days(life), "days, from", len(life), "claims")
