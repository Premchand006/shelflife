"""Write docs/scoreboard.html from results/scoreboard.json. Change this script, not the page."""
import json
from html import escape
from statistics import median

from page import CREDIT, CSS, REPO, SITE, head, nav
from shelflife.chip import ROOT

data = json.loads((ROOT / "results" / "scoreboard.json").read_text(encoding="utf-8"))
AGES, table, TOOLS = data["ages"], data["table"], data["tools"]
LINES = {  # tool: (colour, dash, marker, short name)
    "qiskit": ("blue", "", "circle", "Qiskit, that day's data"),
    "mapomatic": ("orange", "7 4", "square", "mapomatic"),
    "tket": ("violet", "2 4", "diamond", "tket"),
    "history": ("green", "10 3 2 3", "triangle", "14-day history")}


def marker(shape, x, y, colour):
    s = f'fill="var(--{colour})" stroke="var(--paper)" stroke-width="2"'
    if shape == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" {s}/>'
    points = {"square": ((-5, -5), (5, -5), (5, 5), (-5, 5)), "diamond": ((0, -6), (6, 0), (0, 6), (-6, 0)),
              "triangle": ((0, -6), (6, 5), (-6, 5))}[shape]
    return f'<polygon points="{" ".join(f"{x + a:.1f},{y + b:.1f}" for a, b in points)}" {s}/>'


def chart():
    w, h, left, right, top, bottom = 720, 380, 54, 20, 16, 56
    values = [v["gain"] for t in LINES for v in table[t].values()] + [0]
    step = next(s for s in (.5, 1, 2, 5, 10) if (max(values) - min(values)) / s <= 7)
    lo, hi = (min(values) // step) * step, -(-max(values) // step) * step
    X = lambda age: left + (w - left - right) * (age / AGES[-1]) ** .5  # square root: early days need room
    Y = lambda v: top + (h - top - bottom) * (hi - v) / (hi - lo)
    out = []
    for k in range(round((hi - lo) / step) + 1):
        v = lo + k * step
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--{"muted" if v == 0 else "line"})"/>'
                   f'<text x="{left - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{f"{v:+g}" if v else 0}</text>')
    out += [f'<text x="{X(a):.1f}" y="{h - bottom + 22}" text-anchor="middle">{a}</text>' for a in AGES]
    out.append(f'<text x="{(left + w - right) / 2}" y="{h - 8}" text-anchor="middle">Age of the compiled circuit, days</text>')
    for tool, (colour, dash, shape, name) in LINES.items():
        at = [(X(a), Y(table[tool][str(a)]["gain"])) for a in AGES]
        out.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in at)}" fill="none" stroke="var(--{colour})" '
                   f'stroke-width="2" stroke-dasharray="{dash}"/>')
        for a, (x, y) in zip(AGES, at):
            v = table[tool][str(a)]
            out.append(f'<g><title>{escape(name)}, {a} days old: {v["gain"]:+.2f} points '
                       f'({v["ci95"][0]:+.2f} to {v["ci95"][1]:+.2f})</title><circle cx="{x:.1f}" cy="{y:.1f}" r="12" '
                       f'fill="transparent"/>{marker(shape, x, y, colour)}</g>')
    words = "; ".join(f"{n}: {table[t]['0']['gain']:+.1f} when new, {table[t][str(AGES[-1])]['gain']:+.1f} after {AGES[-1]} days"
                      for t, (*_, n) in LINES.items())
    legend = "".join(
        f'<li><svg width="46" height="16" viewBox="0 0 46 16" aria-hidden="true"><line x1="0" x2="46" y1="8" y2="8" '
        f'stroke="var(--{c})" stroke-width="2" stroke-dasharray="{d}"/>{marker(s, 23, 8, c)}</svg> {escape(n)}</li>'
        for c, d, s, n in LINES.values())
    return (f'<ul class="legend">{legend}</ul><div class="scroll" tabindex="0" role="region" aria-label="Chart"><svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="Points above Qiskit without '
            f'error data, by age. {escape(words)}. The table below has every number." font-size="13" fill="var(--muted)">'
            f'{"".join(out)}</svg></div>')


def row(tool):
    if not table[tool]:
        return f'<tr><th scope="row">{escape(TOOLS[tool])}</th><td colspan="{len(AGES) + 1}">Absent: no circuit completed</td></tr>'
    cells = "".join(f'<td>{v["gain"]:+.2f}<br><span class="note">{v["ci95"][0]:+.2f} to {v["ci95"][1]:+.2f}</span></td>'
                    if tool != "plain" else f'<td>0<br><span class="note">{v["success"]:.1f}% success</span></td>'
                    for v in table[tool].values())
    done = data["outcomes"][tool]
    failed = sum(n for k, n in done.items() if k != "ok")
    return f'<tr><th scope="row">{escape(TOOLS[tool])}</th>{cells}<td>{failed} of {sum(done.values())}</td></tr>'


check = data["mapomatic_check"]
fresh = {t: {tuple(r[:3]): r[5] for r in data["rows"] if r[4] == t and r[3] == 0} for t in ("plain", "qiskit")}
typical = 100 * median(fresh["qiskit"][k] - fresh["plain"][k] for k in fresh["qiskit"].keys() & fresh["plain"].keys())
versions = ", ".join(f"{k} {v}" for k, v in data["versions"].items())
title = "Compiler scoreboard: how circuit choices age"
desc = ("Five ways to compile the same quantum circuits, scored for four weeks as the chip changes. "
        "Replayed from real IBM calibration data.")
css = """
.chart { display: block; min-width: 34rem; width: 100%; font-size: 13px !important; }
.legend { list-style: none; padding: 0; margin: 0 0 .5rem; display: flex; flex-wrap: wrap; gap: .1rem 1.25rem; font-size: .9375rem; }
.legend li { display: flex; align-items: center; gap: .5rem; margin: 0; }
table { min-width: 54rem; } thead th { white-space: nowrap; } tbody th { min-width: 13rem; } td { white-space: nowrap; }
"""
extra = f'<meta property="og:image" content="{SITE}assets/keep-or-recompile.png">\n<meta name="twitter:card" content="summary_large_image">\n'
html = head(title, desc, SITE + "scoreboard.html", css=CSS + css, extra=extra) + f"""<body>
<main>
{nav()}
<header class="hero">
<h1>Which compiler's choices last?</h1>
<p>Five ways to compile the same {len(data["circuits"])} circuits, scored for {AGES[-1]} days as the chip changes. A line above zero beats Qiskit level 3 without error data on the same day.</p>
<p class="note">Replayed from real IBM calibration data. Nothing here ran on a quantum computer.</p>
</header>
<figure>
<h2 style="margin-top:1rem">Points above Qiskit without error data</h2>
{chart()}
<figcaption>One point is one more correct result in every 100 runs. The age axis is stretched for the first days. Hover over a mark for its 95% range.</figcaption>
</figure>
<section>
<h2>What it shows</h2>
<p>Using error data matters most. With it, Qiskit gains {table["qiskit"]["0"]["gain"]:.1f} points on average on a new circuit. Half of the circuits gain less than {typical:.1f} points: the average is pulled up by cases where Qiskit, without error data, picks a very bad part of the chip.</p>
<p>Between Qiskit, mapomatic and the 14-day history the differences are small, and their ranges overlap at every age. This project's 14-day history shows no clear advantage for choosing qubits.</p>
</section>
<section>
<h2>Every number</h2>
<div class="scroll" tabindex="0" role="region" aria-label="Scoreboard table"><table>
<thead><tr><th scope="col">Tool</th>{"".join(f'<th scope="col">{a} days</th>' for a in AGES)}<th scope="col">Left out</th></tr></thead>
<tbody>{"".join(row(t) for t in TOOLS)}</tbody></table></div>
<p class="note">On a small screen, scroll the table sideways. Small numbers are 95% ranges. "Left out" counts circuits that crashed or were not shown to do the same job.</p>
</section>
<section>
<h2>Method</h2>
<ol>
<li>Every {data["compile_every_days"]} days, each tool compiles the circuits for <code>{"</code> and <code>".join(data["chips"])}</code>, using only data published by that day.</li>
<li>Each result is scored by exact simulation on the rates published the next day, then again as it ages.</li>
<li>mapomatic and the 14-day history both move the same Qiskit circuit to other qubits. Only the data they use differs.</li>
<li>Outputs are proven to do the same job with MQT QCEC. tket's output loses its layout, so its exact noiseless results are compared instead, which is a check and not a proof.</li>
<li>Ranges come from resampling 4-week blocks. mapomatic's layouts were scored with NumPy, which gave the same cost as mapomatic in all {len(check)} cases compared.</li>
</ol>
<p class="note">Versions: {versions}. Only one tket setup has been tried, and tket users have not reviewed it. The two chips were also used to design the 14-day rule, so its line may flatter it. <a href="{REPO}/blob/main/experiments/scoreboard.py">See the code</a> or <a href="{REPO}/blob/main/results/scoreboard.json">the data</a>.</p>
</section>
</main>
<footer><p>{CREDIT} Independent project, not affiliated with IBM, Quantinuum or Anthropic.</p></footer>
</body>
</html>
"""

if __name__ == "__main__":
    (ROOT / "docs" / "scoreboard.html").write_text(html, encoding="utf-8", newline="\n")
    print("scoreboard page KB", len(html) // 1024)
