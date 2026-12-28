"""Every published number traces to a results file, and every local link works."""
import json
import re
from html.parser import HTMLParser
from math import comb
from urllib.parse import unquote, urldefrag

import pytest

import build_text as text
from shelflife import __version__
from shelflife.chip import ROOT

DOCS = ROOT / "docs"
README = ROOT / "README.md"
read = lambda n: json.loads((ROOT / "results" / f"{n}.json").read_text(encoding="utf-8"))


def test_generated_texts_are_up_to_date():
    for path, want in text.render().items():
        assert path.read_text(encoding="utf-8") == want, f"run experiments/build_text.py ({path.name})"


@pytest.mark.parametrize("script,page", [("build_site", "index.html"), ("build_scoreboard", "scoreboard.html")])
def test_generated_pages_are_up_to_date(script, page):
    html = __import__(script).html
    assert (DOCS / page).read_text(encoding="utf-8") == html, f"run experiments/{script}.py"
    assert "<script src" not in html and "default-src 'none'" in html


def test_result_table_in_the_readme_matches_the_final_run():
    """Reads the table back and compares it with the file, without the code that wrote it."""
    final = read("decide_final")
    saved = final["tables"]["14"]["all"]["policies"]
    lines = README.read_text(encoding="utf-8").split("<!-- generated: result -->")[1].split("<!-- end")[0].splitlines()
    table = [[c.strip().strip("*") for c in x.strip("|").split("|")] for x in lines if x.startswith("| ")][2:]
    assert sorted(r[0] for r in table) == sorted(final["policies"].values())
    names = {v: k for k, v in final["policies"].items()}
    for name, *cells in table:
        for cell, (measure, v) in zip(cells, saved[names[name]].items(), strict=True):
            digits = 0 if measure == "recompiles" else 2 if measure == "average_gain" else 1
            numbers = [float(x) for x in re.findall(r"[+-]?\d+\.?\d*", cell)]
            assert numbers[0] == pytest.approx(v["value"], abs=0.51 * 10**-digits), (name, measure)
            if len(numbers) == 3:
                digits = 2 if measure == "average_gain" else 0
                assert numbers[1:] == pytest.approx(v["ci95"], abs=0.51 * 10**-digits), (name, measure)


def test_verdict_is_told_as_it_is():
    word = "passed" if read("decide_final")["verdict"]["passed"] else "failed"
    for path in (README, DOCS / "index.html", DOCS / "preprint.md"):
        assert f"test {word}" in path.read_text(encoding="utf-8").replace("Test", "test")


def test_version_1_numbers_match_their_files():
    readme, final, phase2, tuning = README.read_text(encoding="utf-8"), read("final"), read("phase2"), read("tuning")
    table = readme.split("| Method (same shot budget) |")[1].splitlines()[2:6]
    for row, found in zip(final["table"], table, strict=True):  # same order; one label is longer in the README
        cells = [c.strip() for c in found.replace("*", "").strip("|").split("|")]
        for got, want in zip(cells[1:], (row["Approved"], row["False claims"], row["Real wins kept"]), strict=True):
            assert str(want).replace("-", "–").startswith(got.split(" ")[0]), (row["Method"], got, want)
    main = final["variants"]["main"]
    cert, null = main["certificates"], tuning["null"]["forced"]
    rate = lambda n: f"{100 * (1 - 0.025 ** (1 / n)):.0f}%"
    rows = [r for r in read("final_rows") if r.get("variant") == "main" and r["approved"]]
    by_search = {}
    for r in rows:
        by_search.setdefault(r["seed"], []).append(r["lifetime"] >= final["shelf_life_days"])
    equal = sum(sum(v) / len(v) for v in by_search.values()) / len(by_search)
    blocks = len({r["day"] // 14 for r in rows})
    searches = len({(c["chip"], c["day"], c["task"]) for c in read("lifetimes")["claims"]})
    p = 2 * comb(null["rival_issued"], 0) / 2 ** null["rival_issued"]  # exact paired test, all one way
    for want in (f"{100 * phase2['with gate errors']['table'][0]['false_rate']:.0f}% of claimed layout gains",
                 f"{cert['issued']} approvals came from {cert['searches_with_one']} of {final['searches']} searches",
                 f"{100 * cert['true_at_expiry']:.0f}% of certificates", f"their {final['shelf_life_days']}-day expiry",
                 f"In {null['runs']} worlds with no real gain it issued {null['issued']} certificates",
                 f"fooled in {null['rival_issued']}", f"(p = {p:.2f})", f"{100 * equal:.0f}% were still true",
                 f"only {blocks} two-week blocks", f"0–{rate(blocks)}", f"rests on {searches} tuning searches"):
        assert want in readme, want


# ---------------------------------------------------------------------- links

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.links += [a[k] for k in ("href", "src") if a.get(k)]
        if "id" in a:
            self.ids.add(a["id"])


def links_and_anchors(path):
    body = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        p = Links()
        p.feed(body)
        return p.links, p.ids
    plain = re.sub(r"```.*?```", "", body, flags=re.S)
    heads = re.findall(r"^#+ (.+)$", plain, re.M)
    slug = lambda h: re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
    return re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", plain)), {slug(h) for h in heads}


REPO, SITE = "https://github.com/Premchand006/shelflife", "https://premchand006.github.io/shelflife/"


def local_target(path, link):
    """The file in this repo that a link means, or None if it leads elsewhere."""
    if m := re.fullmatch(rf"{REPO}/(?:blob|tree)/main/([^#]+)", link):
        return ROOT / m[1]
    if link.startswith(SITE):
        return DOCS / link.removeprefix(SITE)
    if re.match(r"[a-z]+:", link):
        return None
    return path.parent / unquote(link) if link else path


def broken_links():
    pages = [README, *ROOT.glob("*.md"), ROOT / "arena" / "README.md", *DOCS.rglob("*.md"), *DOCS.rglob("*.html")]
    private = {"PROGRESS.md", "BUILD.md", "ShelfLife_PRD.md"}  # local notes, not in the repo
    count, bad = 0, []
    for path in sorted({p for p in pages if p.name not in private and p.name.lower() != "build.md"}):
        for link in links_and_anchors(path)[0]:
            url, anchor = urldefrag(link)
            target = local_target(path, url)
            if target is None:
                continue
            count += 1
            if target.is_dir():
                target = next((target / n for n in ("index.html", "README.md") if (target / n).exists()), target)
            if not target.exists() or anchor and target.is_file() and anchor not in links_and_anchors(target)[1]:
                bad.append(f"{path.relative_to(ROOT).as_posix()}: {link}")
    return count, bad


def test_local_links_work():
    count, bad = broken_links()
    assert count > 60 and not bad


def test_version_is_the_same_everywhere():
    assert __version__ == "0.2.0"
    assert f'version = "{__version__}"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"version: {__version__}" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f"## {__version__} (" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_beginner_issues_are_complete():
    files = sorted((DOCS / "issues").glob("[0-9]*.md"))
    assert len(files) == 12
    for f in files:
        body = f.read_text(encoding="utf-8")
        assert all(x in body for x in ("**Goal.**", "**Files to touch**", "**Finish line.**"))


def test_facts_for_ai_engines_match_the_page():
    import build_site
    page = (DOCS / "index.html").read_text(encoding="utf-8")
    facts = (DOCS / "llms.txt").read_text(encoding="utf-8")
    assert facts == build_site.llms, "run experiments/build_site.py"
    for question, answer in build_site.QUESTIONS:
        assert question in page and answer in facts
    data = json.loads(re.search(r'ld\+json">(.*?)</script>', page)[1])
    assert data["version"] == __version__ and f'datetime="{data["dateModified"]}"' in page
    assert (DOCS / build_site.CARD).exists()
    for link in re.findall(r"\]\(([^)]+)\)", facts):
        target = local_target(DOCS / "llms.txt", link)
        assert target is None or target.exists(), link


def test_no_page_shows_an_old_expiry_stamp():
    for path in DOCS.rglob("*.html"):
        assert "best before" not in path.read_text(encoding="utf-8").lower()
