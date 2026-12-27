"""The generated pages and the game's files."""
import json
import re
from importlib.util import find_spec

import numpy as np
import pytest

import page
from shelflife.chip import DAILY, ROOT

PLAY, DOCS = ROOT / "docs" / "play", ROOT / "docs"


def test_game_is_small_and_asks_nobody_else():
    files = sorted(p for p in PLAY.iterdir())
    assert [p.name for p in files] == ["cases.json", "game.css", "game.js", "index.html"]
    assert sum(p.stat().st_size for p in files) < 200_000
    for p in files:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"https?:|(?<!:)//[a-z0-9-]+\.[a-z]|@import|url\(", text), p.name
    html = (PLAY / "index.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in html and "unsafe" not in html
    assert "chosen to have a clear answer" in html and "Nothing here ran on a quantum computer" in html


def test_game_cases_are_clear_and_balanced():
    cases = json.loads((PLAY / "cases.json").read_text(encoding="utf-8"))
    saved = json.loads((ROOT / "results" / "decide_tuning.json").read_text(encoding="utf-8"))
    rows = {(c, d, a, round(100 * t, 1), w) for c, _, d, a, t, _, _, w in saved["rows"]}
    from datetime import date
    from shelflife.bundle import day_number
    assert len(cases) == 120 and sum(c["gain"] > 0 for c in cases) == 60
    for c in cases:
        assert abs(c["gain"]) > 0.5 and len(c["old"]) == len(c["new"]) == 14
        assert c["chip"] in ("ibm_marrakesh", "ibm_kingston") and c["why"].endswith(".")
        assert (c["chip"], day_number(date.fromisoformat(c["date"])), c["age"], c["gain"], c["rule"]) in rows


def test_game_uses_the_colours_of_the_other_pages():
    css = (PLAY / "game.css").read_text(encoding="utf-8")
    assert page.variables(page.LIGHT) in css and page.variables(page.DARK) in css


def test_scoreboard_page_comes_from_its_results(monkeypatch):
    data = json.loads((ROOT / "results" / "scoreboard.json").read_text(encoding="utf-8"))
    html = (DOCS / "scoreboard.html").read_text(encoding="utf-8")
    assert len(data["mapomatic_check"]) >= 10
    assert max(abs(x["mapomatic"] - x["numpy"]) for x in data["mapomatic_check"]) < 1e-9
    assert "settings not yet reviewed by tket users" in html
    for tool, name in data["tools"].items():
        assert page.escape(name) in html
        for v in data["table"][tool].values():
            assert tool == "plain" or f"{v['gain']:+.2f}" in html


def test_scoreboard_table_follows_from_its_rows():
    pytest.importorskip("scipy")
    import scoreboard
    data = json.loads((ROOT / "results" / "scoreboard.json").read_text(encoding="utf-8"))
    rows = [dict(zip(data["row_columns"], r)) for r in data["rows"]]
    assert scoreboard.summary(rows) == data["table"]


@pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")
def test_a_moved_circuit_is_still_proven_and_scored_right():
    import scoreboard as s
    from shelflife.chip import ChipHistory
    from shelflife.decide import rates, score
    h = ChipHistory("ibm_kingston")
    for task in ("bv-8", "qft-5", "grover-4"):
        qc = s.benchmark(task)[0]
        c = s.qiskit3(qc, s.target_for(h.snapshot(60)))
        # any permutation of the qubits is the same circuit under new names
        moved = s.move(c, dict(enumerate(np.random.default_rng(0).permutation(h.n_qubits).tolist())))
        assert s.prove(qc, moved)[0] and s.same_distribution(qc, moved)
        broken = moved.copy()
        del broken.data[next(k for k, i in enumerate(broken.data) if i.operation.name == "cz")]
        assert not s.prove(qc, broken)[0]  # the output distribution alone can miss this
        flipped = moved.copy()
        flipped.data.insert(0, type(moved.data[0])(s.XGate(), [flipped.qubits[s.used_qubits(moved)[0]]], []))
        assert not s.prove(qc, flipped)[0] and not s.same_distribution(qc, flipped)
        r, qubits = rates(h, 60), sorted(s.used_qubits(c))
        cost = s.layout_costs(c, qubits, np.array([qubits]), s.cost_tables(r, h.n_qubits))[0]
        assert np.exp(cost) == pytest.approx(score(c, r))


@pytest.mark.skipif(find_spec("mapomatic") is None,
                    reason="needs `uv sync --group bench`")
def test_our_layout_costs_agree_with_mapomatic():
    import scoreboard as s
    for task in ("ghz-5", "qft-5"):
        x = s.compare_with_mapomatic(("ibm_marrakesh", task, 90))
        assert x["mapomatic"] == pytest.approx(x["numpy"], abs=1e-9)
