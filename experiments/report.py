"""Build every published number for the final run from results/final_rows.json."""
import json

import numpy as np

from shelflife.chip import ROOT

RES = ROOT / "results"
rows = json.loads((RES / "final_rows.json").read_text())
locked = json.loads((RES / "locked.json").read_text())
DAYS = json.loads((RES / "lifetimes.json").read_text())["forecast_days"]
rng = np.random.default_rng(0)


def interval(claims, stat):
    """Bootstrap over 14-day blocks of start dates: nearby claims share the same drift."""
    blocks = {}
    for r in claims:
        blocks.setdefault(r["day"] // 14, []).append(r)
    blocks = list(blocks.values())
    vals = [stat([r for i in rng.integers(len(blocks), size=len(blocks)) for r in blocks[i]])
            for _ in range(2000)]
    vals = [v for v in vals if v is not None]
    return [round(float(x), 3) for x in np.quantile(vals, [.025, .975])] if vals else None


def measure(claims, ok, real):
    share = lambda num, den: (lambda d: sum(num(r) for r in d) / len(d) if d else None)
    false = lambda c: (lambda a: sum(not real(r) for r in a) / len(a) if a else None)([r for r in c if ok(r)])
    kept = lambda c: (lambda a: sum(ok(r) for r in a) / len(a) if a else None)([r for r in c if real(r)])
    n = sum(ok(r) for r in claims)
    zero = n and false(claims) == 0
    return dict(approved=n, false_approved=sum(ok(r) and not real(r) for r in claims),
                false_rate=false(claims),
                # a bootstrap of zero events is always [0, 0]; use the exact bound instead, counting
                # searches rather than claims, because claims from one search are not independent
                false_ci95=[0.0, round(1 - 0.025 ** (1 / len({r["seed"] for r in claims if ok(r)})), 3)] if zero else interval(claims, false),
                real=sum(real(r) for r in claims), real_kept=kept(claims), real_kept_ci95=interval(claims, kept))


methods = {
    "published": ("Trust today's published data", lambda r: r["published_gain"] > 0, lambda r: r["real"]),
    "recheck": ("Published data, 3 daily rechecks",
                lambda r: r["published_gain"] > 0 and all(r["recheck"]), lambda r: r["real"]),
    "retest": ("Daily retests, same shots", lambda r: all(g > 0.01 for g in r["shot_recheck"]),
               lambda r: r["rival_real"]),
    "shelflife": ("ShelfLife", lambda r: r["approved"], lambda r: r["real"])}
out = {"searches": len({r["seed"] for r in rows}), "searches_planned": locked["searches"], "shelf_life_days": DAYS, "targets": locked["targets"], "variants": {}}
for name in locked["variants"]:
    claims = [r for r in rows if r["variant"] == name]
    v = {k: measure(claims, ok, real) for k, (_, ok, real) in methods.items()}
    certs = [r for r in claims if r["approved"]]
    alive = lambda c: sum(r["lifetime"] >= DAYS for r in c) / len(c) if c else None
    life = sorted(r["lifetime"] for r in certs)
    v["certificates"] = dict(
        issued=len(certs), searches_with_one=len({r["seed"] for r in certs}),
        true_at_expiry=alive(certs), true_at_expiry_ci95=interval(certs, alive) if certs else None,
        overstated=sum(r["overstated"] for r in certs), median_lifetime=life[len(life) // 2] if life else None,
        share_lasting_14_days=sum(t >= 14 for t in life) / len(life) if life else None,
        survival=[round(sum(t >= d for t in life) / len(life), 3) for d in range(15)] if life else [])
    out["variants"][name] = v

pct = lambda x: "none" if x is None else f"{100 * x:.0f}%"
band = lambda c: "" if not c else f" ({100 * c[0]:.0f}–{100 * c[1]:.0f}%)"
main = out["variants"]["main"]
out["table"] = [{"Method": label, "Approved": main[k]["approved"],
                 "False claims": pct(main[k]["false_rate"]) + band(main[k]["false_ci95"]),
                 "Real wins kept": pct(main[k]["real_kept"]) + band(main[k]["real_kept_ci95"])}
                for k, (label, _, _) in methods.items()]
s, c = main["shelflife"], main["certificates"]
out["headline"] = (
    f"On ibm_fez, a chip held back until the final run, {out['searches']} searches gave {s['approved']} approved claims. "
    f"{s['false_approved']} of them were false, and {pct(s['real_kept'])} of real wins were kept. "
    f"{pct(c['true_at_expiry'])} were still true at their {DAYS}-day expiry date. "
    "Ranges are 95% intervals.")
(RES / "final.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

if __name__ == "__main__":
    print(out["headline"])
    for n, v in out["variants"].items():
        print(n, json.dumps({k: {a: b for a, b in v[k].items() if a != "survival"} for k in v}, indent=None))
