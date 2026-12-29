"""`save` and `check`: every answer, every kind of bad input, and no look at the future."""
import copy
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import date, timedelta

import duckdb
import numpy as np
import pytest
from qiskit import QuantumCircuit, qasm2, qpy
from qiskit.circuit import Parameter

from shelflife import bundle, chip, cli, fetch
from shelflife.bundle import InputError
from shelflife.chip import DAILY, ROOT, ChipHistory
from shelflife.circuits import benchmark, prove

pytestmark = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


@pytest.fixture(scope="module")
def hist():
    return ChipHistory("ibm_kingston")


@pytest.fixture(autouse=True)
def pinned_data_only(monkeypatch, tmp_path):
    """Tests must not depend on whether `fetch --latest` was run on this computer."""
    monkeypatch.setattr(fetch, "LIVE", tmp_path / "live" / "daily.parquet")


@pytest.fixture(scope="module")
def saved(hist, tmp_path_factory):
    path = tmp_path_factory.mktemp("shelf") / "bv.shelf"
    bundle.make(benchmark("bv-6")[0], hist, 200).write(path)
    return path


def run(*args):
    """The real command line, in this process. Returns the exit code."""
    old, sys.argv = sys.argv, ["shelflife", *map(str, args)]
    try:
        cli.main()
    except SystemExit as exc:
        return exc.code or 0
    finally:
        sys.argv = old
    return 0


def tuned(answer):
    """The clearest 14-day-old kingston case with this answer in the tuning results."""
    data = json.loads((ROOT / "results" / "decide_tuning.json").read_text(encoding="utf-8"))
    rows = [dict(zip(data["row_columns"], r)) for r in data["rows"]]
    rows = [r for r in rows if r["chip"] == "ibm_kingston" and r["age"] == 14 and r["answer"] == answer]
    if answer == "NOT SURE":
        return min(rows, key=lambda r: abs(r["history"] - 0.0025))
    return max(rows, key=lambda r: abs(r["history"]))


@pytest.mark.parametrize("want", ["KEEP", "RECOMPILE", "NOT SURE"])
def test_all_three_answers(want, hist):
    r = tuned(want)
    b = bundle.make(benchmark(r["circuit"])[0], hist, r["day"] - 14)
    a, new = bundle.check(b, hist, r["day"])
    assert a.answer == want and new is not None
    assert a.score_new - a.score_old == pytest.approx(r["history"], abs=1e-3)
    assert a.date == str(bundle.day_date(r["day"])) and a.reason.endswith(".")


def test_broken_part_means_recompile_at_once(saved, hist, monkeypatch):
    b = bundle.read_bundle(saved)
    used = {inst.operation.name: [b.compiled.find_bit(q).index for q in inst.qubits] for inst in b.compiled.data}
    a, z = sorted(used["cz"])
    link = next(k for k, e in enumerate(hist.edges.tolist()) if e == [a, z])
    for name, part, words in (("cz", link, f"qubits {a} and {z}"), ("sx", used["sx"][0], f"qubit {used['sx'][0]}"),
                              ("p01", used["measure"][0], f"readout of qubit {used['measure'][0]}")):
        h = copy.deepcopy(hist)
        getattr(h, name)[214, part] = np.nan
        with monkeypatch.context() as m:
            m.setattr(bundle, "make", lambda *a: pytest.fail("compiled although the answer was already known"))
            answer, new = bundle.check(b, h, 214)
        assert answer.answer == "RECOMPILE" and words in answer.reason and new is None
        answer, new = bundle.check(b, h, 214, want_new=True)
        assert answer.answer == "RECOMPILE" and bundle.broken_part(new.compiled, h, 214) is None


def test_check_never_uses_later_data(saved, hist):
    altered = copy.deepcopy(hist)
    rng = np.random.default_rng(0)
    for name in ("t1", "t2", "sx", "p01", "p10", "cz"):
        arr = getattr(altered, name)
        arr[215:] = rng.random(arr[215:].shape)
    (a, x), (b, y) = (bundle.check(bundle.read_bundle(saved), h, 214) for h in (hist, altered))
    assert a == b and x.compiled == y.compiled


def test_round_trip_keeps_the_layout_and_the_proof(saved):
    b = bundle.read_bundle(saved)
    assert (b.chip, b.day) == ("ibm_kingston", 200)
    assert b.compiled.layout is not None and prove(b.original, b.compiled)[0]


def test_saving_twice_gives_the_same_circuits(saved, hist, tmp_path):
    bundle.make(benchmark("bv-6")[0], hist, 200).write(tmp_path / "again.shelf")
    # not the same bytes: Qiskit may list the layout's registers in a different order
    a, b = bundle.read_bundle(tmp_path / "again.shelf"), bundle.read_bundle(saved)
    assert a.original == b.original and a.compiled == b.compiled and (a.chip, a.day) == (b.chip, b.day)


def test_unfinished_proof_and_short_history_give_not_sure(saved, hist, monkeypatch):
    early = bundle.make(benchmark("bv-6")[0], hist, 2)
    a, _ = bundle.check(early, hist, 5)
    assert a.answer == "NOT SURE" and "only 6 of the last 14 days" in a.reason
    assert "published new data" not in bundle.check(early, hist, 6)[0].reason
    # a chip that goes silent keeps its old values, and these are not history
    silent = copy.copy(hist)
    silent.published = hist.published.copy()
    silent.published[201:214] = False
    a, _ = bundle.check(bundle.read_bundle(saved), silent, 214)
    assert a.answer == "NOT SURE" and "only 1 of the last 14 days" in a.reason
    monkeypatch.setattr(bundle, "prove", lambda *a, **k: (False, "no_information"))
    a, new = bundle.check(bundle.read_bundle(saved), hist, 214)
    assert a.answer == "NOT SURE" and "could not be proven" in a.reason and new is None


def test_a_tampered_circuit_is_never_kept(saved, hist):
    b = bundle.read_bundle(saved)
    del b.compiled.data[next(k for k, i in enumerate(b.compiled.data) if i.operation.name == "cz")]
    a, _ = bundle.check(b, hist, 214)
    assert a.answer == "NOT SURE" and "saved compiled circuit could not be proven" in a.reason


def test_old_data_is_mentioned_then_refused(saved, hist):
    b, newest = bundle.read_bundle(saved), bundle.day_date(hist.n_days - 1)
    at = lambda days: bundle.check(b, hist, None, today=newest + timedelta(days=days))[0]
    assert at(3).warning is None and "4 days old" in at(4).warning and "7 days old" in at(7).warning
    assert at(7).score_new is not None
    a = at(8)
    assert a.answer == "NOT SURE" and "8 days old" in a.reason and "fetch --latest" in a.next_step
    assert bundle.check(b, hist, 214, today=newest + timedelta(days=99))[0].score_new is not None


def test_large_circuit_is_quick(hist, tmp_path):
    qasm2.dump(benchmark("ghz-20")[0], tmp_path / "ghz.qasm")
    assert run("save", tmp_path / "ghz.qasm", "--chip", "ibm_kingston", "--day", 200, "-o", tmp_path / "g.shelf") == 0
    start = time.perf_counter()
    assert run("check", tmp_path / "g.shelf", "--day", 214) == 0
    assert time.perf_counter() - start < 20


def test_command_line(saved, tmp_path, capsys):
    assert run("check", saved, "--day", 214, "--json") == 0
    a = json.loads(capsys.readouterr().out)
    assert a["answer"] in ("KEEP", "RECOMPILE", "NOT SURE") and a["date"] == "2026-09-03" and a["data_date"] == "2026-12-14"
    assert run("check", saved, "--date", "2026-09-03", "--out", tmp_path / "new.shelf",
               "--badge", tmp_path / "b.json") == 0
    out = capsys.readouterr().out
    assert out.startswith(a["answer"] + ": ") and out.isascii() and "Saved the new version" in out
    assert bundle.read_bundle(tmp_path / "new.shelf").day == 214
    assert run("check", saved) == 0  # today's date is far from the pinned data
    assert capsys.readouterr().out.startswith("NOT SURE: The newest data here is")


# ------------------------------------------------------------------ bad input

def bad_circuits():
    qc = QuantumCircuit(2, 2); qc.h(0); qc.cx(0, 1)
    yield "no measurement", qc.copy()
    mid = qc.copy(); mid.measure(0, 0); mid.x(0); mid.measure(1, 1)
    yield "mid-circuit measurement", mid
    flow = qc.copy(); flow.measure(0, 0)
    with flow.if_test((0, 1)):
        flow.x(1)
    yield "control flow", flow
    free = qc.copy(); free.rx(Parameter("theta"), 0); free.measure_all()
    yield "parameters without a value: theta", free
    reset = qc.copy(); reset.reset(0); reset.measure_all()
    yield "resets a qubit", reset
    twice = qc.copy(); twice.measure([0, 1], [0, 0])
    yield "same classical bit", twice


@pytest.mark.parametrize("words,qc", list(bad_circuits()), ids=lambda x: x if isinstance(x, str) else "")
def test_unsupported_circuits_are_named(words, qc, tmp_path, capsys):
    with open(tmp_path / "c.qpy", "wb") as f:
        qpy.dump(qc, f)
    assert run("save", tmp_path / "c.qpy", "--chip", "ibm_kingston", "--day", 200, "-o", tmp_path / "x.shelf") == 2
    err = capsys.readouterr().err
    assert words in err and "Traceback" not in err and not (tmp_path / "x.shelf").exists()


def test_compiled_input_is_refused(saved):
    assert "already compiled" in bundle.problem(bundle.read_bundle(saved).compiled)


def test_bad_files_options_and_days(saved, tmp_path, capsys):
    good = tmp_path / "ok.qasm"
    qasm2.dump(benchmark("bv-4")[0], good)
    def file(name, data):
        (tmp_path / name).write_bytes(data)
        return tmp_path / name
    def altered(name, **changes):
        with zipfile.ZipFile(saved) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        parts["meta.json"] = json.dumps(json.loads(parts["meta.json"]) | changes)
        with zipfile.ZipFile(tmp_path / name, "w") as z:
            for n, d in parts.items():
                z.writestr(n, d)
        return tmp_path / name
    out = ("--chip", "ibm_kingston", "-o", tmp_path / "x.shelf")
    with zipfile.ZipFile(saved) as z:
        whole = z.read("original.qpy")
    include = b'OPENQASM 2.0;\ninclude "ok.qasm";\n'
    cases = [
        (("save", tmp_path / "none.qasm", *out), "no file"),
        (("save", tmp_path, *out), "no file"),
        (("save", file("a.qasm", b"hello"), *out), "not a circuit"),
        (("save", file("b.qasm", b"OPENQASM 2.0; nonsense"), *out), "not valid OpenQASM 2"),
        (("save", file("i.qasm", include), *out), "not valid OpenQASM 2"),
        (("save", file("c.qpy", b"QISKIT" + bytes(40)), *out), "exactly one circuit"),
        (("save", file("t.qpy", whole[:len(whole) // 2]), *out), "not a readable QPY"),
        (("save", file("d.bin", bytes(range(128, 256))), *out), "neither text nor QPY"),
        (("save", good, "--chip", "ibm_nowhere", "-o", tmp_path / "x.shelf"), "unknown chip"),
        (("save", good, *out, "--day", 9999), "no data for"),
        (("save", good, *out, "--day", -1), "no data for"),
        (("save", good, *out, "--day", 10**12), "no data for"),
        (("save", good, *out, "--date", "yesterday"), "not a date"),
        (("save", good, *out, "--date", "1999-01-01"), "no data for"),
        (("save", good, "--chip", "ibm_kingston", "--day", 200, "-o", tmp_path / "no" / "x.shelf"), "could not be written"),
        (("check", tmp_path / "none.shelf"), "no file"),
        (("check", good), "not a usable .shelf"),
        (("check", saved, "--day", 199), "Choose a later day"),
        (("check", altered("m1.shelf", chip="ibm_x")), "unknown chip"),
        (("check", altered("m2.shelf", day="soon")), "bad day"),
        (("check", altered("m3.shelf", format=2)), "unknown format"),
    ]
    for args, words in cases:
        assert run(*args) == 2, args
        err = capsys.readouterr().err
        assert words in err and err.startswith("shelflife: ") and err.count("\n") == 1, (args, err)
    with pytest.raises(InputError, match="working ones"):
        wide = QuantumCircuit(157); wide.measure_all()
        bundle.compile_for(wide, ChipHistory("ibm_kingston"), 200)


def test_a_shelf_file_with_extra_members_is_refused(saved, tmp_path):
    data = io.BytesIO(saved.read_bytes())
    with zipfile.ZipFile(data, "a") as z:
        z.writestr("../evil.py", "x")
    (tmp_path / "e.shelf").write_bytes(data.getvalue())
    with pytest.raises(InputError, match="nothing else"):
        bundle.read_bundle(tmp_path / "e.shelf")


def test_openqasm3_works_or_says_what_is_missing(tmp_path, monkeypatch):
    path = tmp_path / "c.qasm"
    path.write_text('OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc = measure q;\n')
    monkeypatch.setitem(sys.modules, "qiskit_qasm3_import", None)  # makes the import fail
    with pytest.raises(InputError, match="pip install qiskit-qasm3-import"):
        bundle.read_circuit(path)


# ----------------------------------------------------------------------- data

def test_data_folder_choices(monkeypatch, tmp_path):
    monkeypatch.delenv("SHELFLIFE_DATA", raising=False)
    assert chip.data_folder() == ROOT / "data"
    monkeypatch.setenv("SHELFLIFE_DATA", str(tmp_path))
    assert chip.data_folder() == tmp_path.resolve()
    monkeypatch.delenv("SHELFLIFE_DATA")
    monkeypatch.setattr(chip, "ROOT", tmp_path)
    assert chip.data_folder().name == "shelflife" and tmp_path not in chip.data_folder().parents


def raw_file(path, days=20, drop=()):
    """A tiny log in the dataset's own layout, ending `days` days after the first."""
    con = duckdb.connect()
    con.execute(f"""CREATE TABLE t AS
        SELECT b.backend, f.family AS property_family, q AS qubit_a,
               CASE WHEN f.family = 'cz_error' THEN CAST(q + 1 AS DOUBLE) END AS qubit_b,
               0.01 AS value, false AS is_failure_ceiling, 666.0 AS "SN",
               TIMESTAMPTZ '2026-02-01 12:00:00+00' + INTERVAL 1 DAY * d AS observed_time,
               TIMESTAMPTZ '2026-02-01 11:00:00+00' + INTERVAL 1 DAY * d AS calibrated_time
        FROM range({days}) r(d), range(4) s(q), (VALUES ('ibm_marrakesh'), ('ibm_kingston')) b(backend),
             (VALUES ('T1'), ('T2'), ('sx_error'), ('prob_meas0_prep1'), ('prob_meas1_prep0'), ('cz_error')) f(family)""")
    for name in drop:
        con.execute(f"ALTER TABLE t DROP {name}")
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")
    con.close()
    return path


def test_latest_data_goes_to_live_only(tmp_path, monkeypatch):
    before = DAILY.stat().st_mtime_ns
    raw = raw_file(tmp_path / "raw.parquet")
    monkeypatch.setattr(fetch, "newest_revision", lambda: ("abc", ["data/x.parquet"]))
    monkeypatch.setattr(fetch, "download", lambda url, out: (out.parent.mkdir(parents=True, exist_ok=True),
                                                             out.write_bytes(raw.read_bytes())))
    live = fetch.fetch_latest()
    assert live == fetch.LIVE and sorted(p.name for p in live.parent.iterdir()) == ["daily.parquet", "source.json"]
    assert DAILY.stat().st_mtime_ns == before
    h = fetch.newest_history("ibm_kingston")
    # the last reading, at noon on 20 February, belongs to the midnight that ends that day
    assert h.n_days == 21 and bundle.day_date(h.n_days - 1) == date(2026, 2, 21)
    with pytest.raises(fetch.DataError, match="no history"):
        fetch.newest_history("ibm_fez")
    # a changed dataset must not replace the good copy
    good = live.read_bytes()
    raw_file(raw, drop=["is_failure_ceiling"])
    with pytest.raises(fetch.DataError, match="is_failure_ceiling"):
        fetch.fetch_latest()
    raw.write_bytes(b"<html>busy</html>")
    with pytest.raises(fetch.DataError, match="not a readable"):
        fetch.fetch_latest()
    assert live.read_bytes() == good and len(list(live.parent.iterdir())) == 2


def test_history_length_is_a_choice():
    short = ChipHistory("ibm_kingston", last_day=date(2026, 3, 1))
    full = ChipHistory("ibm_kingston")
    assert (short.n_days, full.n_days) == (29, 317)
    np.testing.assert_array_equal(short.sx, full.sx[:29])


def test_missing_data_is_explained(tmp_path):
    qasm2.dump(benchmark("bv-4")[0], tmp_path / "ok.qasm")
    r = subprocess.run([sys.executable, "-m", "shelflife.cli", "save", str(tmp_path / "ok.qasm"), "--chip",
                        "ibm_kingston", "-o", str(tmp_path / "x")], capture_output=True, text=True, env=os.environ | {"SHELFLIFE_DATA": str(tmp_path)})
    assert r.returncode == 2 and "Traceback" not in r.stderr and "fetch --latest" in r.stderr


def test_out_never_fails_silently(saved, tmp_path, capsys, monkeypatch):
    out = tmp_path / "new.shelf"
    assert run("check", saved, "--day", 214, "--json", "--out", out) == 0 and out.exists()
    capsys.readouterr()
    out.unlink()

    def fail(*a):
        raise InputError("no luck")
    monkeypatch.setattr(bundle, "make", fail)
    assert run("check", saved, "--day", 214, "--json", "--out", out) == 1
    said = capsys.readouterr()
    assert json.loads(said.out)["no_new_version"] == "no luck" and "nothing was saved" in said.err and not out.exists()


def test_a_comment_does_not_change_the_version(tmp_path):
    path = tmp_path / "c.qasm"
    text = qasm2.dumps(benchmark("bv-6")[0])
    path.write_text("// converted from OPENQASM 3.0\n" + text)
    assert bundle.read_circuit(path).num_qubits == benchmark("bv-6")[0].num_qubits


@pytest.mark.parametrize("answer", [b"<html>busy</html>", b"[]", b"{}"])
def test_an_unexpected_reply_is_explained(answer, monkeypatch):
    monkeypatch.setattr(fetch.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(answer))
    with pytest.raises(fetch.DataError, match="Hugging Face"):
        fetch.newest_revision()


def test_proof_works_without_stderr(monkeypatch):
    def closed(fd):
        raise OSError("bad file descriptor")
    monkeypatch.setattr("shelflife.circuits.os.dup", closed)
    qc = benchmark("bv-6")[0]
    assert prove(qc, qc.copy())[0]


def test_a_chip_that_leaves_the_dataset_keeps_its_history(tmp_path, monkeypatch):
    raw, small = raw_file(tmp_path / "raw.parquet"), tmp_path / "small.parquet"
    fetch.LIVE.parent.mkdir(parents=True)
    fetch.build_live([raw], "one")
    con = duckdb.connect()
    con.read_parquet(str(raw)).filter("backend = 'ibm_marrakesh'").write_parquet(str(small))
    fetch.build_live([small], "two")
    assert fetch.newest_history("ibm_kingston").n_days == fetch.newest_history("ibm_marrakesh").n_days == 21
    source = json.loads(fetch.LIVE.with_name("source.json").read_text(encoding="utf-8"))
    assert source["kept_from_an_older_copy"] == ["ibm_kingston"]
    con.read_parquet(str(raw)).filter("backend = 'other'").write_parquet(str(small))
    con.close()
    with pytest.raises(fetch.DataError, match="any chip"):
        fetch.build_live([small], "three")


def test_a_silent_chip_gets_useful_advice(saved, hist):
    silent, newest = copy.copy(hist), bundle.day_date(hist.n_days - 1)
    silent.newest_anywhere = newest + timedelta(days=13)
    a = bundle.check(bundle.read_bundle(saved), silent, None, today=newest + timedelta(days=13))[0]
    assert a.answer == "NOT SURE" and "published nothing since 2026-12-14" in a.reason
    assert "fetch" not in a.next_step and "another chip" in a.next_step


def test_save_warns_about_old_data(tmp_path, capsys):
    source = ROOT / "examples" / "grover-5.qasm"
    assert run("save", source, "--chip", "ibm_kingston", "--day", 200, "-o", tmp_path / "a.shelf") == 0
    assert "Warning" not in capsys.readouterr().out
    assert run("save", source, "--chip", "ibm_kingston", "-o", tmp_path / "b.shelf") == 0
    assert "Warning: The newest data here is" in capsys.readouterr().out


def test_download_progress_shows_megabytes(tmp_path, monkeypatch, capsys):
    class Reply(io.BytesIO):
        def __init__(self, data, headers):
            super().__init__(data)
            self.headers = headers
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.close()

    data = b"x" * 4_000_000
    monkeypatch.setattr(fetch.urllib.request, "urlopen",
                        lambda *a, **k: Reply(data, {"Content-Length": str(len(data))}))
    fetch.download("https://example.invalid/file", tmp_path / "out.part")
    assert "100% (4 of 4 MB)" in capsys.readouterr().out

    # No Content-Length: still works, and reports megabytes downloaded.
    big = b"x" * 26_000_000
    monkeypatch.setattr(fetch.urllib.request, "urlopen",
                        lambda *a, **k: Reply(big, {}))
    fetch.download("https://example.invalid/file", tmp_path / "out2.part")
    out = capsys.readouterr().out
    assert "MB downloaded" in out and "%" not in out
    assert (tmp_path / "out2.part").stat().st_size == len(big)
