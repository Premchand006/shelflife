"""Write the project page, docs/index.html, from the saved results. No scripts, no trackers."""
import json
import re
from datetime import date
from html import escape

import build_text as text
from page import CREDIT, REPO, SITE, head, nav
from shelflife import __version__
from shelflife.chip import ROOT
from shelflife.strip import BLUE, GRID, INK, LOOK, MUTED, ORANGE, strip

RES = ROOT / "results"
CARD = "assets/keep-or-recompile.png"  # made by experiments/build_card.py
read = lambda n: json.loads((RES / n).read_text(encoding="utf-8"))
final, certs, phase2, tuning, llm = (read(n + ".json") for n in ("final", "demo", "phase2", "tuning", "llm_arm"))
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
    "I": "01110 00100 00100 00100 00100 00100 01110", "K": "10001 10010 10100 11000 10100 10010 10001",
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
            f'aria-label="{escape(label)}">{"".join(dots)}</svg>')


def survival(values):
    """Share of approved gains still at or above their promise, by day since issue."""
    w, h, left, top, bottom = 640, 260, 48, 16, 40
    X = lambda d: left + (w - left - 70) * d / 14
    Y = lambda v: top + (h - top - bottom) * (1 - v)
    path = f"M{X(0):.1f} {Y(values[0]):.1f}" + "".join(
        f"H{X(d):.1f}V{Y(v):.1f}" for d, v in enumerate(values) if d)
    grid = "".join(f'<line x1="{left}" x2="{X(14):.0f}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--line)"/>'
                   f'<text x="{left - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{pct(v)}</text>' for v in (0, .5, 1))
    days = "".join(f'<text x="{X(d):.1f}" y="{h - 16}" text-anchor="middle">day {d}</text>' for d in (0, 7, 14))
    hover = "".join(f'<rect x="{X(d) - 14:.1f}" y="{top}" width="28" height="{h - top - bottom}" fill="transparent">'
                    f'<title>Day {d}: {pct(v)} still true</title></rect>' for d, v in enumerate(values))
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Share of approved gains still true: '
            f'{pct(values[DAYS])} on day {DAYS}, {pct(values[7])} on day 7, {pct(values[14])} on day 14" '
            f'font-size="13" fill="var(--muted)">{grid}{days}'
            f'<line x1="{X(DAYS):.1f}" x2="{X(DAYS):.1f}" y1="{top}" y2="{h - bottom}" stroke="var(--orange)" '
            f'stroke-width="2" stroke-dasharray="6 4"/>'
            f'<text x="{X(DAYS) + 8:.1f}" y="{Y(.12):.1f}" fill="var(--ink)">expiry date, day {DAYS}</text>'
            f'<path d="{path}" fill="none" stroke="var(--blue)" stroke-width="2"/>'
            f'<text x="{X(14) + 8:.1f}" y="{Y(values[14]) + 4:.1f}" fill="var(--ink)">{pct(values[14])}</text>{hover}</svg>')


hero = max(certs, key=lambda c: (c["status"] == "active", c["events"][-1]["day"] - c["issued_day"]))
lapsed = next((c for c in certs if c["status"] == "expired"
               and 1 <= sum(e["kind"] == "renewed" for e in c["events"]) <= 4 and c["gain_lower_bound"] > .02), certs[0])
lost = next((c for c in certs if c["status"] == "cancelled"), certs[-1])
span = lambda c: c["events"][-1]["day"] - c["issued_day"]


def example(c, title, text):
    return (f'<figure><h4>{title}</h4><p>{text}</p>{themed(strip(c, 720, 200))}'
            f'<figcaption>{escape(c["task_name"])} on {c["chip"]}. Promised '
            f'{100 * c["gain_lower_bound"]:.1f} points, {LOOK[c["status"]][1].lower()} on day {span(c)}.</figcaption></figure>')


table = "".join(f'<tr{" class=ours" if r["Method"] == "ShelfLife" else ""}><th scope="row">{escape(r["Method"])}</th>'
                f'<td>{r["Approved"]}</td><td>{r["False claims"]}</td><td>{r["Real wins kept"]}</td></tr>'
                for r in final["table"])
p2 = phase2["with gate errors"]
null = tuning["null"]["forced"]
sk, skn = tuning["skeptic_vs_random"], tuning["skeptic_vs_none"]
gain = llm["mean_best_true_gain"]


def themed(svg):
    """The certificate strip has fixed colours; let it follow light and dark mode here."""
    for colour, name in ((BLUE, "blue"), (ORANGE, "orange"), (INK, "ink"), (MUTED, "muted"), (GRID, "line"),
                         ("#dcecf4", "block"), ("#fff", "paper")):
        svg = svg.replace(colour, f"var(--{name})")
    return svg


def helped_and_hurt():
    """Two bars per policy: how often recompiling helped, and how often it hurt."""
    names, w, left, scale = ("always", "today", "rule"), 440, 2, 9.5
    policies, out, y = text.F["policies"], [], 0
    for k in names:
        out.append(f'<text x="{left}" y="{y + 18}" fill="var(--ink)" font-weight="{650 if k == "rule" else 400}">'
                   f'{escape(text.final["policies"][k])}</text>')
        for j, (kind, colour) in enumerate((("helped", "blue"), ("hurt", "orange"))):
            v, top = policies[k][kind], y + 28 + j * 24
            out.append(f'<g><title>{kind} in {v["value"]:.1f}% ({v["ci95"][0]:.1f} to {v["ci95"][1]:.1f}%)</title>'
                       f'<rect x="{left}" y="{top}" width="{v["value"] * scale:.1f}" height="16" rx="2" fill="var(--{colour})"/>'
                       f'<text x="{left + v["value"] * scale + 8:.1f}" y="{top + 13}">{kind} {v["value"]:.1f}%</text></g>')
        y += 96
    words = "; ".join(f'{text.final["policies"][k]}: helped {policies[k]["helped"]["value"]:.1f}%, hurt '
                      f'{policies[k]["hurt"]["value"]:.1f}%' for k in names)
    return (f'<svg viewBox="0 0 {w} {y - 8}" role="img" aria-label="Share of decisions where recompiling helped or hurt. '
            f'{escape(words)}" font-size="14" fill="var(--muted)">{"".join(out)}</svg>')


bold = lambda x: re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", re.sub(r"`(.+?)`", r"<code>\1</code>", re.sub(
    r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', escape(x, quote=False))))
decision_rows = "".join(
    f'<tr{" class=ours" if k == "rule" else ""}><th scope="row">{escape(name)}</th>{"".join(f"<td>{c}</td>" for c in cs)}</tr>'
    for k, name, cs in text.rows(text.F))
title = "ShelfLife: keep your compiled quantum circuit, or recompile it?"
released = re.search(r'date-released: "?([0-9-]+)', (ROOT / "CITATION.cff").read_text(encoding="utf-8"))[1]
day_text = f"{date.fromisoformat(released).day} {date.fromisoformat(released):%B %Y}"
chips = [*text.tuning["chips"], *text.final["chips"]]
DEFINITION = ("ShelfLife is a free, open-source Python tool that tells you whether to keep a compiled quantum circuit or "
              "recompile it today.")
rule_ = text.locked["rule"]
QUESTIONS = [  # shown on the page and in llms.txt; every number comes from a results file
    ("Should you always recompile a quantum circuit on the newest calibration data?",
     f"Not always. {text.HEADLINE.replace('the rule hurt', 'recompiling only when ShelfLife said so hurt')} Always recompiling still had the higher average gain, {text.AVERAGE['always']:.2f} points against "
     f"{text.AVERAGE['rule']:.2f}, so ShelfLife is for people who want to avoid harm."),
    ("When does ShelfLife say to recompile?",
     f"ShelfLife says RECOMPILE when the new circuit's estimated success is more than {100 * rule_['margin']:.1f} percentage points higher, "
     f"judged on the median error rates of the last {rule_['window_days']} days. It also says so when the chip reports a part of the old "
     "circuit as broken. A smaller gain is NOT SURE, and no gain is KEEP."),
    ("Why can recompiling make a quantum circuit worse?",
     "Error readings are noisy and drift from day to day. A compiler that trusts one day's reading can move a circuit to qubits that only "
     "looked good that day."),
    ("Which quantum chips does ShelfLife support?",
     f"ShelfLife supports three IBM processors: {', '.join(f'`{c}`' for c in chips[:-1])} and `{chips[-1]}`. It reads OpenQASM 2, "
     "OpenQASM 3 and Qiskit's QPY files, and needs no IBM account."),
    ("Was ShelfLife tested on a quantum computer?",
     "No. Every result is replayed from real IBM calibration data, from 1 February to 14 December 2026, and success is simulated from "
     "the published error rates.")]
desc = ("Chips change daily. ShelfLife uses two weeks of IBM calibration data to say when recompiling a quantum circuit "
        "is likely to help. Free and open source.")
schema = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": "ShelfLife", "description": DEFINITION,
          "version": __version__, "datePublished": "2026-12-25", "dateModified": released, "isAccessibleForFree": True,
          "codeRepository": REPO, "url": SITE, "programmingLanguage": "Python",
          "image": SITE + CARD, "license": "https://opensource.org/license/mit",
          "author": {"@type": "Person", "name": "Prem Chand", "url": "https://github.com/Premchand006"},
          "keywords": "quantum circuit optimization, qubit layout, calibration drift, Qiskit, recompile"}
extra = f"""<meta property="og:image" content="{SITE}{CARD}">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="640">
<meta property="og:image:alt" content="Keep or recompile? ShelfLife checks a compiled quantum circuit against two weeks of chip data">
<meta name="twitter:card" content="summary_large_image">
"""

html = head(title, desc, SITE, extra=extra, schema=schema) + f"""<body>
<main>
{nav()}
<header class="hero">
{stamp(["KEEP OR", "RECOMPILE"], "Keep or recompile")}
<h1>Should you recompile your quantum circuit today?</h1>
<p>{DEFINITION} A compiled circuit is tied to certain qubits, and their quality changes daily. ShelfLife looks at the last {text.locked["rule"]["window_days"]} days of chip data and answers <strong>keep</strong>, <strong>recompile</strong> or <strong>not sure</strong>.</p>
<p><a href="play/">Try it yourself in the game</a>, or <a href="#start">run it on your own circuit</a>.</p>
<p class="note">Everything here is replayed from real IBM calibration data. Nothing here ran on a quantum computer. By <a href="https://github.com/Premchand006">Prem Chand</a>. Version {__version__}, updated <time datetime="{released}">{day_text}</time>.</p>
</header>

<section>
<h2>Recompiling every time can hurt</h2>
<p>{bold(text.HEADLINE)} "Hurt" means that recompiling lost more than 1 point of success, and "helped" means that it gained more than 1.</p>
<figure>{helped_and_hurt()}
<figcaption>Share of {text.F["decisions"]} decisions on <code>ibm_fez</code>, circuits {text.AGE} days old.</figcaption></figure>
<p>{bold(text.MARK)}</p>
<div class="scroll" tabindex="0" role="region" aria-label="Results of the locked test"><table>
<thead><tr><th scope="col">Policy</th><th scope="col">Recompiles</th><th scope="col">Helped</th><th scope="col">Hurt</th><th scope="col">Average gain, points</th></tr></thead>
<tbody>{decision_rows}</tbody></table></div>
<p class="note">Brackets are 95% ranges. "Perfect choice" knows the next day's data, so nobody can reach it.</p>
</section>

<section>
<h2>What this does not show</h2>
<ul>{"".join(f"<li>{bold(x)}</li>" for x in text.LIMITS)}</ul>
</section>

<section id="questions">
<h2>Questions and answers</h2>
{"".join(f'<h3 class="sub">{escape(q)}</h3><p>{bold(a)}</p>' for q, a in QUESTIONS)}
</section>

<section id="start">
<h2>Run it on your circuit</h2>
<pre><code>git clone {REPO}
cd {REPO.rsplit("/", 1)[-1]}
uv sync
uv run shelflife save examples/grover-5.qasm --chip ibm_kingston --day 200 -o my.shelf
uv run shelflife check my.shelf --day 214</code></pre>
<p>It needs <a href="https://docs.astral.sh/uv/">uv</a> and a normal laptop. The <a href="{REPO}#quick-start">README</a> shows how to use today's data and your own file. A <a href="{REPO}/blob/main/docs/action.md">GitHub Action</a> can check your circuit every week.</p>
</section>

<section>
<h2>Play the game</h2>
<p>Ten real cases, two weeks of data each. Keep or recompile? See if you can beat the rule. <a href="play/">Play now</a>.</p>
</section>

<section id="arena">
<h2>Enter the Arena</h2>
<p>Write one small Python function that decides when to recompile, and see where it ranks. There is nothing to install. Season 1 is scored on April 2027 data, which does not exist yet, and entries close on 31 March 2027. <a href="{REPO}/tree/main/arena">Read the five steps</a>.</p>
</section>

<section>
<h2>Compare compilers</h2>
<p>{bold(text.README_BOARD)} <a href="scoreboard.html">See the scoreboard</a>.</p>
</section>

<section id="v1">
<h2>Version 1: improvements with an expiry date</h2>
<p>ShelfLife began by searching for better circuits than Qiskit's own. In the IBM history we replayed, {pct(p2["table"][0]["false_rate"])} of claimed layout gains did not hold 5 to 10 days later. So it tests each one on fresh data and says how long to trust it.</p>
<p class="note">These results come from a simulated chip driven by real IBM calibration history, not from quantum hardware.</p>
<h3>Three certificates, three endings</h3>
<p>The blue line is the true gain, which the agent never sees. The dashed line is what the certificate promised. The certificate was valid in the shaded area.</p>
{example(hero, "Renewed", "The gain lasted, and each fresh proof extended the date.")}
{example(lapsed, "Expired", "The next proof was not strong enough, so the certificate lapsed.")}
{example(lost, "Cancelled", "A daily retest showed that the promise no longer held.")}
<h3 class="sub">{ours["false_approved"]} false approvals in {ours["approved"]} on the held-back chip</h3>
<p>The rules were fixed first. Then ShelfLife ran {final["searches"]} searches on <code>ibm_fez</code> history. A claim is false if its true average gain during testing was one percentage point or less.</p>
<div class="scroll"><table>
<thead><tr><th scope="col">Method</th><th scope="col">Approved</th><th scope="col">False claims</th><th scope="col">Real wins kept</th></tr></thead>
<tbody>{table}</tbody></table></div>
<p class="note">Brackets are 95% intervals. The {ours["approved"]} approvals came from only {cert["searches_with_one"]} searches, so the ranges are wide. Those searches cluster in 10 two-week blocks; counting blocks instead, the range for ShelfLife's false claims is 0–31%. Earlier, separate tests in this project had used <code>ibm_fez</code> history, so it was held back from tuning but not completely unseen.</p>
<p>Simple daily retests with the same number of shots did well too: {pct(rival["false_rate"])} false and {pct(rival["real_kept"])} of real wins kept. The difference is that ShelfLife's error limit holds by design, while the retest rule has none. In {null["runs"]} simulated worlds where nothing was better, ShelfLife issued {null["issued"]} certificates and the retest rule was fooled in {null["rival_issued"]}, a difference small enough to be chance.</p>
<h3 class="sub">How long gains last</h3>
<figure>{survival(cert["survival"])}
<figcaption>Share of the {cert["issued"]} approved gains on <code>ibm_fez</code> that had stayed at or above their promise every day so far.</figcaption></figure>
<p>On this chip {pct(cert["true_at_expiry"])} were still true at the {DAYS}-day expiry date, against a target of 90%. Most lasted two weeks or more, but on the two chips used for tuning only {pct(tuned_14)} did. The date is short because it has to cover the gains that fail first. It is also uncertain: it rests on 31 tuning searches, and if each search on this chip counts equally, 89% were still true at expiry.</p>
<h3 class="sub">How it works</h3>
<p>The language model suggests and doubts. Plain code decides, so no wording can talk its way to an approval.</p>
<ul>
<li><strong>Search.</strong> 200 versions of a circuit are compiled, and each is proven to do the same job as the original.</li>
<li><strong>Doubt.</strong> A sceptic spends test shots where they are most likely to change its mind.</li>
<li><strong>Judge.</strong> Old and new circuits run side by side on fresh data. The bar rises with every version tried.</li>
<li><strong>Date.</strong> The expiry date comes from how long earlier gains lasted. Daily retests renew or cancel it.</li>
</ul>
<h3 class="sub">What did not work, and what is not proven</h3>
<ul>
<li>The sceptic beat random test choice by {sk["extra_proven_real_wins"]} proven wins over 210 searches. It did no better than giving all its shots to the Judge (difference {skn["extra_proven_real_wins"]}).</li>
<li>The language model has not been shown to help. In {llm["searches"]} searches its best circuits averaged {100 * gain["llm"]:+.1f} points, against {100 * gain["evolution"]:+.1f} for evolution without it. That is too few to tell. The main results above use evolution alone.</li>
<li>The proof that the Judge tolerates drift is our own. No expert has reviewed it or this project yet.</li>
</ul>
</section>

<p>Read <a href="{REPO}/blob/main/docs/statistics.md">how the Judge works</a> or <a href="{REPO}/blob/main/docs/preprint-v1.md">the first paper draft</a>. ShelfLife is free under the MIT licence, and <a href="{REPO}/blob/main/CONTRIBUTING.md">contributions are welcome</a>.</p>
</main>
<footer>
<p>{CREDIT} Simulator error matched to <a href="https://github.com/asif-saad/qbench">qbench</a> by Asif Mohammed Saad, CC BY 4.0. Independent project, not affiliated with IBM or Anthropic.</p>
</footer>
</body>
</html>
"""

llms = f"""# ShelfLife

> {DEFINITION} It uses the last {rule_["window_days"]} days of published IBM calibration data. Everything is replayed from real IBM calibration data, and nothing ran on a quantum computer.

By Prem Chand. Version {__version__}, updated {day_text}. MIT licence.

## Questions and answers

{chr(10).join(f"### {q}{chr(10) * 2}{a}{chr(10)}" for q, a in QUESTIONS)}
## Read before quoting the results

{text.MARK}

{chr(10).join("- " + x for x in text.LIMITS)}

## Pages

- [Project page]({SITE}): the result, its limits and a quick start
- [Compiler scoreboard]({SITE}scoreboard.html): five ways to compile the same circuits, scored as the chip changes
- [Game]({SITE}play/): ten real cases, keep or recompile
- [Source code and README]({REPO})
- [Paper draft]({REPO}/blob/main/docs/preprint.md): method, results and related work
- [Glossary]({REPO}/blob/main/docs/glossary.md): the terms in plain words
- [Locked test results]({REPO}/blob/main/results/decide_final.json): every decision, as JSON
"""

if __name__ == "__main__":
    docs = ROOT / "docs"
    (docs / "index.html").write_text(html, encoding="utf-8", newline="\n")
    (docs / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n", newline="\n")
    urls = "".join(f"<url><loc>{SITE}{p}</loc><lastmod>{released}</lastmod></url>" for p in ("", "play/", "scoreboard.html"))
    (docs / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/'
                                      f'schemas/sitemap/0.9">{urls}</urlset>\n', newline="\n")
    (docs / "llms.txt").write_text(llms, encoding="utf-8", newline="\n")
    (docs / ".nojekyll").write_text("")
    print("description length", len(desc), "| title length", len(title), "| page KB", len(html) // 1024)
