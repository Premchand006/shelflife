"""Keep the tuning-chip results as small tables that can be committed."""
import json

import numpy as np

from common import summary
from shelflife.chip import ROOT

load = lambda n: json.loads((ROOT / "runs" / f"{n}.json").read_text())


def wins(rows):
    out = {}
    for r in rows:
        k = (r["chip"], r["seed"])
        out[k] = out.get(k, 0) + bool(r["approved"] and r["real"])
    return out


compare, null, known = load("compare"), load("null"), load("known")
out = {"compare": {}, "null": {}, "known": {}}
for name, rows in compare.items():
    rows = [dict(r, rival_real=r.get("rival_real", r["real"])) for r in rows]
    s = summary(rows)
    # these rows predate scoring the rival on its own window; final.py has the fair version
    out["compare"][name] = {k: s[k] for k in ("claims", "real", "shelflife", "recheck", "no_check", "overstated")}
for name, rows in null.items():
    runs = {(r["chip"], r["seed"]) for r in rows}
    out["null"][name] = dict(runs=len(runs), issued=len({(r["chip"], r["seed"]) for r in rows if r["approved"]}),
                             rival_issued=len({(r["chip"], r["seed"]) for r in rows
                                               if all(g > 0.01 for g in r["shot_recheck"])}))
for name, rows in known.items():
    s = summary([dict(r, rival_real=r.get("rival_real", r["real"])) for r in rows])
    out["known"][name] = {k: s[k] for k in ("claims", "real", "shelflife", "overstated")}
rng, base = np.random.default_rng(0), wins(compare["greedy"])
for other in ("random", "none"):
    o = wins(compare[other])
    x = np.array([base[k] - o[k] for k in base])
    boot = [x[rng.integers(len(x), size=len(x))].sum() for _ in range(5000)]
    out[f"skeptic_vs_{other}"] = dict(extra_proven_real_wins=int(x.sum()),
                                      ci95=[float(v) for v in np.quantile(boot, [.025, .975])])
(ROOT / "results" / "tuning.json").write_text(json.dumps(out, indent=1))
print(json.dumps({k: v for k, v in out.items() if k.startswith(("null", "skeptic", "known"))}, indent=0))
