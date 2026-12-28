"""The look shared by the generated pages: colours, type, header and footer. No scripts, no trackers."""
import json
import os
from html import escape

REPO = os.environ.get("SHELFLIFE_REPO", "https://github.com/Premchand006/shelflife")
SITE = os.environ.get("SHELFLIFE_SITE", "https://premchand006.github.io/shelflife/")
ICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'%3E"
        "%3Ccircle cx='4' cy='4' r='3' fill='%230b7fab'/%3E%3C/svg%3E")
CREDIT = ('Chip history: <a href="https://huggingface.co/datasets/phanerozoic/qiskit-calibration-drift">Qiskit '
          'Calibration Drift</a>, CC BY 4.0, condensed to daily values.')

# docs/play/game.css repeats these colours, and a test compares the two
LIGHT = dict(ink="#16202c", muted="#55636f", paper="#f6f8fa", line="#cfd8e0", blue="#0b7fab", orange="#c2571a",
             violet="#6b4fb3", green="#2e8b57", link="#086487", block="#e8edf2")
DARK = dict(ink="#e7edf2", muted="#a5b3bf", paper="#11181f", line="#33414d", blue="#3fa9d6", orange="#e0783c",
            violet="#a08be0", green="#3f9f68", link="#7cc7e8", block="#1c2731")
variables = lambda colours: " ".join(f"--{k}: {v};" for k, v in colours.items())

CSS = f"""
:root {{ color-scheme: light dark; {variables(LIGHT)} }}
@media (prefers-color-scheme: dark) {{ :root {{ {variables(DARK)} }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink);
  font: 400 1.0625rem/1.6 "Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", Helvetica, sans-serif; }}
main, footer {{ width: min(100% - 2.5rem, 46rem); margin-inline: auto; }}
.hero {{ padding: 4rem 0 1rem; }}
h1 {{ font-size: clamp(2.1rem, 6.4vw, 3.5rem); line-height: 1.08; letter-spacing: -.025em; font-weight: 650;
  margin: 0 0 1.25rem; text-wrap: balance; }}
h2 {{ font-size: 1.65rem; line-height: 1.2; letter-spacing: -.015em; font-weight: 650; margin: 4rem 0 .75rem; text-wrap: balance; }}
h3.sub {{ font-size: 1.35rem; line-height: 1.25; margin: 2.75rem 0 .75rem; }}
h4 {{ font-size: 1.0625rem; font-weight: 650; margin: 0 0 .25rem; }}
h3 {{ font-size: 1.125rem; font-weight: 650; margin: 0 0 .25rem; }}
p {{ margin: 0 0 1rem; max-width: 68ch; }}
.stamp {{ display: block; width: min(100%, 31rem); margin: 0 0 2.25rem -.15rem; transform: rotate(-1.6deg); fill: var(--blue); }}
.note {{ color: var(--muted); font-size: .9375rem; }}
a {{ color: var(--link); text-underline-offset: .18em; }}
a:focus-visible, summary:focus-visible, .scroll:focus-visible {{ outline: 3px solid var(--orange); outline-offset: 3px; border-radius: 2px; }}
figure {{ margin: 2.25rem 0; }}
figure p {{ margin-bottom: .5rem; }}
figcaption {{ color: var(--muted); font-size: .9375rem; }}
svg {{ max-width: 100%; height: auto; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; min-width: 33rem; font-variant-numeric: tabular-nums; }}
th, td {{ text-align: left; padding: .6rem .9rem .6rem 0; border-bottom: 1px solid var(--line); font-weight: 400; vertical-align: top; }}
thead th {{ color: var(--muted); font-size: .9375rem; }}
.ours th, .ours td {{ font-weight: 650; border-bottom-color: var(--blue); }}
pre {{ background: var(--block); padding: 1rem 1.1rem; overflow-x: auto; font-size: .9375rem; line-height: 1.55; border-radius: 4px; }}
li {{ margin-bottom: .5rem; max-width: 66ch; }}
ul, ol {{ padding-left: 1.3rem; }}
nav ul {{ list-style: none; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: .25rem 1.25rem; }}
nav {{ padding-top: 1rem; }}
nav a {{ display: inline-block; padding: .35rem 0; }}
@media (max-width: 40rem) {{ figure svg {{ font-size: 20px; }} .hero {{ padding-top: 2.5rem; }} }}
footer {{ padding: 3rem 0 4rem; color: var(--muted); font-size: .9375rem; }}
"""


def nav(up=""):
    """Links between the pages. `up` leads from the current page to docs/."""
    links = [("Home", up or "./"), ("Play", f"{up}play/"), ("Scoreboard", f"{up}scoreboard.html"),
             ("Arena", f"{REPO}/tree/main/arena"), ("GitHub", REPO)]
    return '<nav aria-label="Main"><ul>' + "".join(f'<li><a href="{h}">{t}</a></li>' for t, h in links) + "</ul></nav>"


def head(title, desc, url, extra="", schema=None, css=CSS):
    data = f'<script type="application/ld+json">{json.dumps(schema).replace("</", "<" + chr(92) + "/")}</script>\n' if schema else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="ShelfLife">
<meta name="author" content="Prem Chand">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<link rel="icon" href="{ICON}">
{extra}{data}<style>{css}</style>
</head>
"""
