"""The Arena must score its starters correctly and survive any player."""
import json
import re
import subprocess
import sys
import time
from datetime import date

import pytest

from shelflife.chip import DAILY, ROOT

sys.path.insert(0, str(ROOT / "arena"))
import accept_entry  # noqa: E402
import new_season  # noqa: E402
import score  # noqa: E402

PLAYERS = ROOT / "arena" / "players"


@pytest.fixture(scope="module")
def practice():
    return score.load("practice")


def small(season, n=40):
    return season | {"cases": season["cases"][:n]}


def play(tmp_path, source, season, seconds=20):
    path = tmp_path / "x.py"
    path.write_text(source, encoding="utf-8")
    return score.play(path, [score.question(season, c) for c in season["cases"]], seconds)


def test_starters_match_the_published_table(practice):
    """`always`, `never`, `today` and `history_rule` are the same policies as in the tuning study."""
    table = {r["player"]: r for r in score.run(practice, [PLAYERS / f"{n}.py" for n in score.STARTERS])}
    saved = json.loads((ROOT / "results" / "decide_tuning.json").read_text(encoding="utf-8"))["tables"]["14"]["all"]
    assert len(practice["cases"]) == saved["decisions"] == 960
    for name in score.STARTERS:
        want = saved["policies"][{"history_rule": "rule"}.get(name, name)]
        assert table[name]["problem"] is None
        for ours, theirs in (("average_gain", "average_gain"), ("helped", "helped"), ("hurt", "hurt"), ("recompiles", "recompiles")):
            assert table[name][ours] == pytest.approx(want[theirs]["value"], abs=0.006), (name, ours)
    assert "practice, not ranked" in score.report(practice, list(table.values()))


BROKEN = {
    "crashes on loading": "raise RuntimeError('no')",
    "has no function": "x = 1",
    "has a syntax error": "def decide(",
    "crashes later": "n = 0\ndef decide(history, old, new):\n    global n\n    n += 1\n    return 1 / (9 - n) > 9",
    "returns text": "def decide(history, old, new): return 'yes'",
    "returns 1": "def decide(history, old, new): return 1",
    "returns nothing": "def decide(history, old, new): pass",
    "exits": "import sys\ndef decide(history, old, new): sys.exit(0)",
    "exits hard": "import os\ndef decide(history, old, new): os._exit(0)",
    "closes everything": "import os\ndef decide(history, old, new):\n    os.closerange(0, 50)\n    return True",
    "has the wrong arguments": "def decide(history): return True",
}


@pytest.mark.parametrize("source", BROKEN.values(), ids=BROKEN)
def test_broken_players_score_as_always_keep(source, practice, tmp_path):
    answers, problem = play(tmp_path, source, small(practice))
    assert answers is None and problem and "\n" not in problem and len(problem) <= 200


@pytest.mark.parametrize("source", [
    "while True: pass", "def decide(history, old, new):\n    while True: pass",
    "import time\ndef decide(history, old, new):\n    time.sleep(99)\n    return True"])
def test_hanging_players_are_stopped(source, practice, tmp_path):
    start = time.perf_counter()
    answers, problem = play(tmp_path, source, small(practice), seconds=3)
    assert answers is None and "longer than 3 seconds" in problem and time.perf_counter() - start < 15


def test_a_broken_player_does_not_affect_the_others(practice, tmp_path):
    (tmp_path / "bad.py").write_text("raise ValueError('| [x](y) <b>')")
    table = score.run(small(practice), [tmp_path / "bad.py", PLAYERS / "always.py"])
    bad = next(r for r in table if r["player"] == "bad")
    assert bad["average_gain"] == bad["recompiles"] == 0
    assert next(r for r in table if r["player"] == "always")["recompiles"] == 100
    line = next(x for x in score.report(practice, table).splitlines() if "| bad |" in x)
    assert "always keep" in line and "<" not in line and "[" not in line and line.count("|") == 8


def test_printing_is_harmless(practice, tmp_path):
    source = "print('true')\ndef decide(history, old, new):\n    print('false')\n    return True"
    answers, problem = play(tmp_path, source, small(practice))
    assert problem is None and answers == [True] * 40


def test_no_question_holds_the_answer_or_later_data(practice):
    log = practice["rates"]
    for case in practice["cases"][::97]:
        q = score.question(practice, case)
        assert set(q) == {"history", "old", "new"}
        assert set(q["history"]) == set(score.HISTORY) and set(q["old"]) == {"sx", "cz", "measure"}
        text = json.dumps(q)
        assert "ibm_" not in text and case["circuit"] not in text and "true" not in text
        k = case["day"] - log[case["chip"]]["first_day"]
        for kind, parts in q["history"].items():
            for part, days in parts.items():
                assert len(days) == 14 and days == log[case["chip"]][kind][part][k - 13:k + 1]


def test_cases_come_in_date_order(practice):
    """A later history contains earlier answers, so the order is part of the secrecy."""
    days = [c["day"] for c in practice["cases"]]
    assert days == sorted(days)


def test_a_player_cannot_ask_for_the_next_case_first(practice, tmp_path):
    source = """
import sys, gc
def decide(history, old, new):
    waiting = [x for x in gc.get_objects() if isinstance(x, dict) and "true" in x and "circuit" in x]
    return bool(waiting) or sys.stdin is not None
"""
    answers, problem = play(tmp_path, source, small(practice))
    assert problem is None and not any(answers)


@pytest.mark.parametrize("source", [
    f"open({str(ROOT / 'arena' / 'seasons' / 'practice.json')!r}).read()",
    f"import pathlib; pathlib.Path({str(DAILY)!r}).read_bytes()",
    "import socket; socket.create_connection(('127.0.0.1', 9))",
    "import subprocess, sys; subprocess.run([sys.executable, '-c', '1'])",
    "import os; os.system('echo hi')",
    "open('note.txt', 'w')",
    "import os; os.truncate('player.py', 0)",
    "import os; os.mkdir('new')",
    "import os; os.chmod('player.py', 0o600)",
    "import os; os.kill(os.getpid(), 9)",
    "import numpy",
    "import shelflife",
])
def test_files_network_and_programs_are_refused(source, practice, tmp_path):
    answers, problem = play(tmp_path, source + "\ndef decide(history, old, new): return True", small(practice))
    assert answers is None and re.search("players may not|No module named", problem)


def test_container_command_has_no_network_and_no_project_files(practice, monkeypatch, tmp_path):
    seen = []

    class Fake(Exception):
        pass

    def popen(command, **kw):
        seen.append(command)
        raise Fake
    monkeypatch.setattr(score.subprocess, "Popen", popen)
    with pytest.raises(Fake):
        score.play(PLAYERS / "always.py", [], container=True)
    text = " ".join(seen[0])
    assert "--network none" in text and "--read-only" in text and "@sha256:" in text and str(ROOT) not in text


def test_only_single_player_files_are_accepted():
    ok = "100644 blob abc\tarena/players/me.py"
    check = accept_entry.problem
    assert check(["A\tarena/players/me.py"], ok, 100) is None
    assert check(["M\tarena/players/me.py"], ok, 100) is None
    assert "2 files" in check(["A\tarena/players/me.py", "M\tarena/score.py"], ok, 100)
    assert "0 files" in check([], "", 0)
    for path in ("arena/score.py", "arena/players/../score.py", "arena/players/Me.py", "arena/players/a/b.py",
                 "arena/players/me.py\n", '"arena/players/\\303\\251.py"', "arena/players/$(x).py"):
        assert "not arena/players" in check([f"A\t{path}"], ok, 100), path
    assert "add or change" in check(["D\tarena/players/me.py"], ok, 100)
    assert "ordinary file" in check(["A\tarena/players/me.py"], "120000 blob abc\tx", 9)
    assert "larger" in check(["A\tarena/players/me.py"], ok, 60_000)


def test_accepting_an_entry_from_a_real_branch(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=tmp_path,
                              check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / "arena" / "players").mkdir(parents=True)
    (tmp_path / "arena" / "score.py").write_text("base")
    git("init", "-q"); git("add", "."); git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("checkout", "-qb", "entry")
    (tmp_path / "arena" / "players" / "me.py").write_text("def decide(history, old, new): return True")
    git("add", "."); git("commit", "-qm", "entry"); git("checkout", "-q", base)
    run = lambda ref: subprocess.run([sys.executable, str(ROOT / "arena" / "accept_entry.py"), base, ref],
                                     cwd=tmp_path, capture_output=True, text=True)
    r = run("entry")
    assert r.returncode == 0 and r.stdout.strip() == "me" and (tmp_path / "arena/players/me.py").exists()
    (tmp_path / "arena/players/me.py").unlink()
    git("checkout", "-q", "entry"); (tmp_path / "arena" / "score.py").write_text("mine")
    git("commit", "-qam", "cheat"); git("checkout", "-q", base)
    r = run("entry")
    assert r.returncode == 0 and not r.stdout and "2 files" in r.stderr and not (tmp_path / "arena/players/me.py").exists()


def test_seasons_need_complete_data():
    d = date
    newest = {"ibm_kingston": d(2027, 5, 3)}
    ask = lambda a, b, n=newest, now=d(2027, 5, 3): new_season.refuse(a, b, n, now)
    assert ask(d(2027, 4, 1), d(2027, 4, 30)) is None
    assert "before --from" in ask(d(2027, 4, 2), d(2027, 4, 1))
    assert "not over yet" in ask(d(2027, 4, 1), d(2027, 5, 2))
    assert "not over yet" in ask(d(2027, 4, 1), d(2027, 6, 1))
    assert "has data up to" in ask(d(2027, 4, 1), d(2027, 4, 30), {"ibm_marrakesh": d(2026, 12, 16)})
    assert "has data up to" in ask(d(2027, 4, 1), d(2027, 4, 30), {"ibm_kingston": d(2027, 5, 1)})
    assert "first possible date" in ask(d(2026, 2, 2), d(2026, 3, 1))


@pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")
def test_a_season_can_be_built(monkeypatch):
    from shelflife.chip import LAST_DAY
    monkeypatch.setattr(new_season, "QBENCH_MIX", ("ghz-3", "bv-4"))
    s = new_season.build("t", ["ibm_kingston"], DAILY, {"ibm_kingston": LAST_DAY}, range(200, 203))
    assert len(s["cases"]) == 6 and s["ranked"]
    # kingston published nothing on days 287 to 290, so days 286 to 289 would give their answers away
    s = new_season.build("t", ["ibm_kingston"], DAILY, {"ibm_kingston": LAST_DAY}, range(285, 291))
    assert {c["day"] for c in s["cases"]} == {285, 290}
    table = score.run(s, [PLAYERS / "history_rule.py", PLAYERS / "always.py"])
    assert all(r["problem"] is None for r in table)


def test_a_dataclass_player_works(practice, tmp_path):
    path = tmp_path / "me.py"
    path.write_text("from __future__ import annotations\nfrom dataclasses import dataclass\n@dataclass\nclass A:\n"
                    "    x: int = 1\ndef decide(history, old, new):\n    return A().x == 1\n")
    questions = [score.question(practice, c) for c in practice["cases"][:3]]
    assert score.play(path, questions) == ([True] * 3, None)


def test_docker_trouble_is_not_blamed_on_players(monkeypatch):
    monkeypatch.setattr(score.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1))
    with pytest.raises(SystemExit, match="docker pull python"):
        score.check_docker()

    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(score.subprocess, "run", missing)
    with pytest.raises(SystemExit, match="not installed"):
        score.check_docker()


def test_error_text_cannot_make_a_link(practice, tmp_path):
    path = tmp_path / "me.py"
    path.write_text("raise ValueError('`see` [x](https://evil.example/login) | **now**')")
    row = next(x for x in score.report(practice, score.run(practice, [path])).splitlines() if "| me |" in x)
    shown = row.split(" | ")[-1]
    assert shown.count("`") == 2 and shown.startswith("`") and "https" in shown.split("`")[1] and row.count("|") == 8
