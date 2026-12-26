"""The keep-or-recompile rule, its measured results, and the lock around the final run."""
import copy
import json

import numpy as np
import pytest
from qiskit import QuantumCircuit

import decide_test as study
from shelflife.chip import DAILY, ROOT, ChipHistory
from shelflife.circuits import Version, compile_version, target_for
from shelflife.decide import MARGIN, WINDOW, decide, rates, score

pytestmark = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


@pytest.fixture(scope="module")
def hist():
    return ChipHistory("ibm_kingston")


def test_three_answers():
    assert (WINDOW, MARGIN) == (14, 0.005)
    assert [decide(g) for g in (-0.1, 0, 0.001, 0.005, 0.0051)] == ["KEEP", "KEEP", "NOT SURE", "NOT SURE", "RECOMPILE"]


def test_score_is_the_chance_that_nothing_fails():
    qc = QuantumCircuit(3, 2)
    qc.sx(0); qc.rz(1, 0); qc.x(1); qc.cz(1, 0); qc.barrier(); qc.measure(0, 0); qc.measure(1, 1)
    r = dict(sx=np.array([.1, .2, 0]), ro=np.array([.05, .1, 0]), cz={(0, 1): .3})
    assert score(qc, r) == pytest.approx(.9 * .8 * .7 * .95 * .9)
    qc.cz(1, 2)  # an unknown link counts as broken
    assert score(qc, r) == pytest.approx(.9 * .8 * .7 * .95 * .9 * .5)
    qc.h(0)
    with pytest.raises(ValueError, match="unsupported gate"):
        score(qc, r)


def test_missing_today_counts_as_broken_whatever_its_history(hist):
    h = copy.deepcopy(hist)
    h.sx[100, 5] = np.nan
    for window in (1, WINDOW):
        assert rates(h, 100, window)["sx"][5] == 0.5
    h.sx[100, 5] = 0.001
    assert rates(h, 100, 1)["sx"][5] == 0.001


def test_no_decision_uses_later_data(hist):
    """Scramble every later day: the compiled circuit, both scores and the answer stay the same."""
    altered = copy.deepcopy(hist)
    rng = np.random.default_rng(0)
    for name in ("t1", "t2", "sx", "p01", "p10", "cz"):
        arr = getattr(altered, name)
        arr[101:] = rng.random(arr[101:].shape)
    out = []
    for h in (hist, altered):
        old, new = (compile_version("bv-6", Version(None, 3, 0), target_for(h.snapshot(d))) for d in (86, 100))
        r = rates(h, 100, WINDOW)
        out.append((old, new, score(old, r), score(new, r)))
    assert out[0] == out[1]


# Section 4 of the v0.2 plan: recompiles, helped, hurt, average gain
EXPECTED = {"always": (100, 34.3, 21.2, .67), "today": (92, 34.2, 20.2, .71),
            "rule": (28, 16.2, 2.2, .77), "perfect": (55, 34.3, 0, 1.67)}


def test_tuning_results_match_the_plan():
    t = json.loads(study.TUNING.read_text(encoding="utf-8"))["tables"]["14"]["all"]
    assert t["decisions"] == 960
    for name, want in EXPECTED.items():
        got = [x["value"] for x in t["policies"][name].values()]
        assert round(got[0]) == want[0]  # the plan gives this column in whole percent
        assert got[1:] == pytest.approx(want[1:], abs=0.2), name


def test_saved_tables_follow_from_the_saved_rows():
    for path in (study.TUNING, study.FINAL):
        if not path.exists():
            continue
        saved = json.loads(path.read_text(encoding="utf-8"))
        rows = [dict(zip(saved["row_columns"], r)) for r in saved["rows"]]
        assert study.table([r for r in rows if r["age"] == 14]) == saved["tables"]["14"]["all"]
        assert all(r["answer"] == decide(r["history"]) for r in rows if abs(r["history"] - MARGIN) > 1e-6)
        if "verdict" in saved:
            assert study.verdict(saved, json.loads(study.LOCKED.read_text(encoding="utf-8"))) == saved["verdict"]


def test_final_run_refuses_when_it_should(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(study, "study", lambda chips: opened.append(chips))
    done = tmp_path / "done.json"
    done.write_text("{}")
    monkeypatch.setattr(study, "FINAL", done)
    with pytest.raises(SystemExit, match="already been done"):
        study.final()
    monkeypatch.setattr(study, "FINAL", tmp_path / "new.json")
    monkeypatch.setattr(study, "TAG", "no-such-tag")
    with pytest.raises(SystemExit, match="does not exist"):
        study.final()

    class Changed:
        def __init__(self, code):
            self.returncode = code
    monkeypatch.setattr(study, "git", lambda *a: Changed(int(a[0] == "diff")))
    with pytest.raises(SystemExit, match="changed since"):
        study.final()
    assert not opened


def test_final_run_saves_a_failure_too(monkeypatch, tmp_path):
    """Dry run on tuning rows changed so that every recompile the rule makes hurts."""
    fake = json.loads(study.TUNING.read_text(encoding="utf-8"))
    true, answer = (fake["row_columns"].index(c) for c in ("true", "answer"))
    for r in fake["rows"]:
        r[true] = -0.05 if r[answer] == "RECOMPILE" else 0.05
    monkeypatch.setattr(study, "study", lambda chips: fake)
    monkeypatch.setattr(study, "lock_problem", lambda: None)
    monkeypatch.setattr(study.platform, "system", lambda: "Linux")
    monkeypatch.setattr(study, "FINAL", tmp_path / "f.json")
    study.final()
    assert json.loads((tmp_path / "f.json").read_text(encoding="utf-8"))["verdict"]["passed"] is False
