"""Write the project page, docs/index.html, from the saved results. No scripts, no trackers."""
import json
import os
from datetime import date
from html import escape

from shelflife.chip import FIRST_DAY, ROOT
from shelflife.strip import BLUE, GRID, INK, LOOK, MUTED, ORANGE, strip

RES = ROOT / "results"
read = lambda n: json.loads((RES / n).read_text(encoding="utf-8"))
final, certs, phase2, tuning, llm = (read(n + ".json") for n in ("final", "demo", "phase2", "tuning", "llm_arm"))
REPO = os.environ.get("SHELFLIFE_REPO", "https://github.com/Premchand006/shelflife")
SITE = os.environ.get("SHELFLIFE_SITE", "https://premchand006.github.io/shelflife/")
DAYS = final["shelf_life_days"]
main = final["variants"]["main"]
ours, rival, cert = main["shelflife"], main["retest"], main["certificates"]
tuned = read("lifetimes.json")["lifetimes"]
tuned_14 = sum(t >= 14 for t in tuned) / len(tuned)
pct = lambda x: f"{100 * x:.0f}%"

FONT = {  # 5x7 dot matrix, one row per string
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111", "3": "01110 10001 00001 00110 00001 10001 01110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "01110 10000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00001 01110",
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01110 10001 10000 10000 10000 10001 01110", "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01110 10001 10000 10111 10001 10001 01110", "J": "00111 00010 00010 00010 00010 10010 01100",
    "L": "10000 10000 10000 10000 10000 10000 11111", "M": "10001 11011 10101 10101 10001 10001 10001",
    "N": "10001 11001 10101 10011 10001 10001 10001", "O": "01110 10001 10001 10001 10001 10001 01110",
    "P": "11110 10001 10001 11110 10000 10000 10000", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
    "Y": "10001 10001 01010 00100 00100 00100 00100", " ": "00000 " * 7}


def stamp(lines, label):
    """Printed like the date on a carton: ink dots with slight, fixed misregistration."""
    width, dots = max(map(len, lines)) * 6, []
    for j, line in enumerate(lines):
        for i, ch in enumerate(line):
            for y, row in enumerate(FONT[ch].split()):
                for x, on in enumerate(row):
                    if on == "1":
                        cx, cy = i * 6 + x + .5, j * 9 + y + .5
                        dots.append(f'<circle cx="{cx + .06 * ((x * 7 + y * 3 + i) % 3 - 1):.2f}" cy="{cy:.1f}" r=".41"/>')
    return (f'<svg class="stamp" viewBox="0 0 {width} {len(lines) * 9 - 1}" role="img" '
            f'aria-label="{escape(label)}" fill="{BLUE}">{"".join(dots)}</svg>')


def survival(values):
    """Share of approved gains still at or above their promise, by day since issue."""
    w, h, left, top, bottom = 640, 260, 48, 16, 40
    X = lambda d: left + (w - left - 70) * d / 14
    Y = lambda v: top + (h - top - bottom) * (1 - v)
    path = f"M{X(0):.1f} {Y(values[0]):.1f}" + "".join(
        f"H{X(d):.1f}V{Y(v):.1f}" for d, v in enumerate(values) if d)
    grid = "".join(f'<line x1="{left}" x2="{X(14):.0f}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{GRID}"/>'
                   f'<text x="{left - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{pct(v)}</text>' for v in (0, .5, 1))
    days = "".join(f'<text x="{X(d):.1f}" y="{h - 16}" text-anchor="middle">day {d}</text>' for d in (0, 7, 14))
    hover = "".join(f'<rect x="{X(d) - 14:.1f}" y="{top}" width="28" height="{h - top - bottom}" fill="transparent">'
                    f'<title>Day {d}: {pct(v)} still true</title></rect>' for d, v in enumerate(values))
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Share of approved gains still true: '
            f'{pct(values[DAYS])} on day {DAYS}, {pct(values[7])} on day 7, {pct(values[14])} on day 14" '
            f'font-size="13" fill="{MUTED}">{grid}{days}'
            f'<line x1="{X(DAYS):.1f}" x2="{X(DAYS):.1f}" y1="{top}" y2="{h - bottom}" stroke="{ORANGE}" '
            f'stroke-width="2" stroke-dasharray="6 4"/>'
            f'<text x="{X(DAYS) + 8:.1f}" y="{Y(.12):.1f}" fill="{INK}">expiry date, day {DAYS}</text>'
            f'<path d="{path}" fill="none" stroke="{BLUE}" stroke-width="2"/>'
            f'<text x="{X(14) + 8:.1f}" y="{Y(values[14]) + 4:.1f}" fill="{INK}">{pct(values[14])}</text>{hover}</svg>')


hero = max(certs, key=lambda c: (c["status"] == "active", c["events"][-1]["day"] - c["issued_day"]))
lapsed = next((c for c in certs if c["status"] == "expired"
               and 1 <= sum(e["kind"] == "renewed" for e in c["events"]) <= 4 and c["gain_lower_bound"] > .02), certs[0])
lost = next((c for c in certs if c["status"] == "cancelled"), certs[-1])
when = date.fromordinal(FIRST_DAY.toordinal() + hero["expires_day"])
stamped = when.strftime("%d %b %Y").upper()
span = lambda c: c["events"][-1]["day"] - c["issued_day"]


def example(c, title, text):
    return (f'<figure><h3>{title}</h3><p>{text}</p>{strip(c, 720, 200)}'
            f'<figcaption>{escape(c["task_name"])} on {c["chip"]}. Promised '
            f'{100 * c["gain_lower_bound"]:.1f} points, {LOOK[c["status"]][1].lower()} on day {span(c)}.</figcaption></figure>')


table = "".join(f'<tr{" class=ours" if r["Method"] == "ShelfLife" else ""}><th scope="row">{escape(r["Method"])}</th>'
                f'<td>{r["Approved"]}</td><td>{r["False claims"]}</td><td>{r["Real wins kept"]}</td></tr>'
                for r in final["table"])
p2 = phase2["with gate errors"]
null = tuning["null"]["forced"]
sk, skn = tuning["skeptic_vs_random"], tuning["skeptic_vs_none"]
gain = llm["mean_best_true_gain"]
SOCIAL_ALT = "ShelfLife: quantum circuit improvements with an expiry date"
title = "ShelfLife: quantum circuit improvements with an expiry date"
desc = (f"Open-source agent that finds better quantum circuits, tests each gain on fresh data and gives it an "
        "expiry date. Built on real IBM calibration history.")
schema = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": "ShelfLife", "description": desc,
          "codeRepository": REPO, "url": SITE, "programmingLanguage": "Python",
          "image": SITE + "assets/social.png", "license": "https://opensource.org/license/mit",
          "author": {"@type": "Person", "name": "Prem Chand", "url": "https://github.com/Premchand006"},
          "keywords": "quantum circuit optimization, qubit layout, calibration drift, e-values, Qiskit"}

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{escape(desc)}">
<link rel="canonical" href="{SITE}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{escape(desc)}">
<meta property="og:url" content="{SITE}">
<meta property="og:site_name" content="ShelfLife">
<meta property="og:image" content="{SITE}assets/social.png">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta property="og:image:alt" content="{SOCIAL_ALT}">
<meta name="twitter:card" content="summary_large_image">
<meta name="author" content="Prem Chand">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'%3E%3Ccircle cx='4' cy='4' r='3' fill='%230b7fab'/%3E%3C/svg%3E">
<script type="application/ld+json">{json.dumps(schema).replace("</", "<\\/")}</script>
<style>
:root {{ --ink: {INK}; --muted: {MUTED}; --paper: #f6f8fa; --line: {GRID}; --blue: {BLUE}; --orange: {ORANGE}; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink);
  font: 400 1.0625rem/1.6 "Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", Helvetica, sans-serif; }}
main, footer {{ width: min(100% - 2.5rem, 46rem); margin-inline: auto; }}
.hero {{ padding: 4rem 0 3rem; }}
h1 {{ font-size: clamp(2.1rem, 6.4vw, 3.5rem); line-height: 1.08; letter-spacing: -.025em; font-weight: 650;
  margin: 0 0 1.25rem; text-wrap: balance; }}
h2 {{ font-size: 1.65rem; line-height: 1.2; letter-spacing: -.015em; font-weight: 650; margin: 4rem 0 .75rem; text-wrap: balance; }}
h3 {{ font-size: 1.125rem; font-weight: 650; margin: 0 0 .25rem; }}
p {{ margin: 0 0 1rem; max-width: 68ch; }}
.stamp {{ display: block; width: min(100%, 31rem); margin: 0 0 2.25rem -.15rem; transform: rotate(-1.6deg); }}
.note {{ color: var(--muted); font-size: .9375rem; }}
a {{ color: #086487; text-underline-offset: .18em; }}
a:focus-visible, summary:focus-visible {{ outline: 3px solid var(--orange); outline-offset: 3px; border-radius: 2px; }}
figure {{ margin: 2.25rem 0; }}
figure p {{ margin-bottom: .5rem; }}
figcaption {{ color: var(--muted); font-size: .9375rem; }}
svg {{ max-width: 100%; height: auto; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; min-width: 33rem; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: left; padding: .6rem .9rem .6rem 0; border-bottom: 1px solid var(--line); font-weight: 400; vertical-align: top; }}
thead th {{ color: var(--muted); font-size: .9375rem; }}
.ours th, .ours td {{ font-weight: 650; border-bottom-color: var(--blue); }}
pre {{ background: #e8edf2; padding: 1rem 1.1rem; overflow-x: auto; font-size: .9375rem; line-height: 1.55; border-radius: 4px; }}
li {{ margin-bottom: .5rem; max-width: 66ch; }}
ul {{ padding-left: 1.15rem; }}
@media (max-width: 40rem) {{ figure svg {{ font-size: 20px; }} .hero {{ padding-top: 2.5rem; }} }}
footer {{ padding: 3rem 0 4rem; color: var(--muted); font-size: .9375rem; }}
</style>
</head>
<body>
<main>
<header class="hero">
{stamp(["BEST BEFORE", stamped], f"Best before {stamped}")}
<h1>Quantum circuit improvements go off. ShelfLife dates them.</h1>
<p>AI agents can find circuits that look better on today's chip. In real IBM calibration history, {pct(p2["table"][0]["false_rate"])} of such gains had vanished 5 to 10 days later. ShelfLife tests each one on fresh data and tells you how long to trust it.</p>
<p class="note">The date above is the current expiry of a real certificate from the demo, now renewed {sum(e["kind"] == "renewed" for e in hero["events"])} times. All results here come from a simulated chip driven by real IBM calibration history, not from quantum hardware.</p>
</header>

<section>
<h2>Three certificates, three endings</h2>
<p>The blue line is the true gain, which the agent never sees. The dashed line is what the certificate promised. The certificate was valid in the shaded area.</p>
{example(hero, "Renewed", "The gain lasted, and each fresh proof extended the date.")}
{example(lapsed, "Expired", "The next proof was not strong enough, so the certificate lapsed.")}
{example(lost, "Cancelled", "A daily retest showed that the promise no longer held.")}
</section>

<section>
<h2>{ours["false_approved"]} false approvals in {ours["approved"]} on the held-back chip</h2>
<p>The rules were fixed first. Then ShelfLife ran {final["searches"]} searches on <code>ibm_fez</code> history. A claim is false if its true average gain during testing was one percentage point or less.</p>
<div class="scroll"><table>
<thead><tr><th scope="col">Method</th><th scope="col">Approved</th><th scope="col">False claims</th><th scope="col">Real wins kept</th></tr></thead>
<tbody>{table}</tbody></table></div>
<p class="note">Brackets are 95% intervals. The {ours["approved"]} approvals came from only {cert["searches_with_one"]} searches, so the ranges are wide. Those searches cluster in 10 two-week blocks; counting blocks instead, the range for ShelfLife's false claims is 0–31%. Earlier, separate tests in this project had used <code>ibm_fez</code> history, so it was held back from tuning but not completely unseen.</p>
<p>Simple daily retests with the same number of shots did well too: {pct(rival["false_rate"])} false and {pct(rival["real_kept"])} of real wins kept. The difference is that ShelfLife's error limit holds by design, while the retest rule has none. In {null["runs"]} simulated worlds where nothing was better, ShelfLife issued {null["issued"]} certificates and the retest rule was fooled in {null["rival_issued"]}, a difference small enough to be chance.</p>
</section>

<section>
<h2>How long gains last</h2>
<figure>{survival(cert["survival"])}
<figcaption>Share of the {cert["issued"]} approved gains on <code>ibm_fez</code> that had stayed at or above their promise every day so far.</figcaption></figure>
<p>On this chip {pct(cert["true_at_expiry"])} were still true at the {DAYS}-day expiry date, against a target of 90%. Most lasted two weeks or more, but on the two chips used for tuning only {pct(tuned_14)} did. The date is short because it has to cover the gains that fail first. It is also uncertain: it rests on 31 tuning searches, and if each search on this chip counts equally, 89% were still true at expiry.</p>
</section>

<section>
<h2>How it works</h2>
<p>The language model suggests and doubts. Plain code decides, so no wording can talk its way to an approval.</p>
<ul>
<li><strong>Search.</strong> 200 versions of a circuit are compiled, and each is proven to do the same job as the original.</li>
<li><strong>Doubt.</strong> A sceptic spends test shots where they are most likely to change its mind.</li>
<li><strong>Judge.</strong> Old and new circuits run side by side on fresh data. The bar rises with every version tried.</li>
<li><strong>Date.</strong> The expiry date comes from how long earlier gains lasted. Daily retests renew or cancel it.</li>
</ul>
</section>

<section>
<h2>What did not work, and what is not proven</h2>
<ul>
<li>The sceptic beat random test choice by {sk["extra_proven_real_wins"]} proven wins over 210 searches. It did no better than giving all its shots to the Judge (difference {skn["extra_proven_real_wins"]}).</li>
<li>The language model has not been shown to help. In {llm["searches"]} searches its best circuits averaged {100 * gain["llm"]:+.1f} points, against {100 * gain["evolution"]:+.1f} for evolution without it. That is too few to tell. The main results above use evolution alone.</li>
<li>The proof that the Judge tolerates drift is our own. No expert has reviewed it or this project yet.</li>
</ul>
</section>

<section>
<h2>Try it</h2>
<pre><code>git clone {REPO}
cd {REPO.rsplit("/", 1)[-1]}
uv sync
uv run shelflife demo
uv run shelflife dashboard</code></pre>
<p>It runs on a normal laptop with no graphics card and no quantum computer. <a href="{REPO}">Read the code on GitHub</a>, or start with <a href="{REPO}/blob/main/docs/statistics.md">how the Judge works</a>. ShelfLife is free under the MIT licence, and <a href="{REPO}/blob/main/CONTRIBUTING.md">contributions are welcome</a>.</p>
</section>
</main>
<footer>
<p>Chip history: <a href="https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift">Qiskit Calibration Drift</a>, CC BY 4.0, condensed to daily values. Simulator error matched to <a href="https://github.com/asif-saad/qbench">qbench</a> by Asif Mohammed Saad, CC BY 4.0. Independent project, not affiliated with IBM or Anthropic.</p>
</footer>
</body>
</html>
"""
docs = ROOT / "docs"
(docs / "index.html").write_text(html, encoding="utf-8")
(docs / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n")
(docs / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/'
                                  f'schemas/sitemap/0.9"><url><loc>{SITE}</loc></url></urlset>\n')
(docs / ".nojekyll").write_text("")
print("description length", len(desc), "| title length", len(title), "| page KB", len(html) // 1024)
