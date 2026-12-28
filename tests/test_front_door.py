"""`demo` must be quick, quiet and leave the published results alone."""
import os
import subprocess
import sys
from pathlib import Path

from qiskit import QuantumCircuit

from shelflife import circuits

ROOT = Path(__file__).parents[1]


def test_demo_prints_saved_results_without_warnings():
    before = (ROOT / "results" / "demo.json").read_bytes()
    r = subprocess.run([sys.executable, "-m", "shelflife.cli", "demo"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stderr == "" and "arning" not in r.stdout
    assert r.stdout.startswith("19 certificates") and "ibm_kingston" in r.stdout
    assert (ROOT / "results" / "demo.json").read_bytes() == before


def test_warnings_from_the_proof_tool_are_hidden_unless_asked(monkeypatch, capfd):
    def noisy(*args, **kw):
        os.write(2, b"[QCEC] Warning: garbage\n")
        raise ValueError
    monkeypatch.setattr(circuits.qcec, "verify", noisy)
    qc = QuantumCircuit(1)
    monkeypatch.delenv("SHELFLIFE_VERBOSE", raising=False)
    assert circuits.prove(qc, qc) == (False, "error: ValueError")
    assert capfd.readouterr().err == ""
    monkeypatch.setenv("SHELFLIFE_VERBOSE", "1")
    circuits.prove(qc, qc)
    assert "Warning" in capfd.readouterr().err
