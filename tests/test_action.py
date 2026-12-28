"""The badge, the GitHub Action's own command and the workflow files."""
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

from shelflife import bundle
from shelflife.chip import DAILY, ROOT

SAMPLE = ROOT / "examples" / "grover-5.shelf"
needs_data = pytest.mark.skipif(not DAILY.exists(), reason="run `shelflife fetch` first")


def test_badge_is_valid_for_every_answer():
    for answer, word in (("KEEP", "fresh"), ("RECOMPILE", "recompile"), ("NOT SURE", "not sure")):
        a = bundle.Answer(answer, "", "", "ibm_kingston", 214, "2026-09-03", "2026-12-14", "2026-08-20")
        b = bundle.badge(a)
        assert b["schemaVersion"] == 1 and b["message"] == f"{word}, 2026-09-03"
        assert set(b) == {"schemaVersion", "label", "message", "color"} and all(b.values())


def action(tmp_path, **env):
    files = {n: str(tmp_path / n) for n in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")}
    return subprocess.run([sys.executable, "-P", "-m", "shelflife.action"], cwd=tmp_path, capture_output=True, text=True,
                          env=os.environ | files | {"SHELFLIFE_FETCH": "false", "SHELFLIFE_DAY": "214",
                                                    "SHELFLIFE_DATA": str(ROOT / "data")} | env)


@needs_data
def test_action_command(tmp_path):
    r = action(tmp_path, BUNDLE=str(SAMPLE))
    assert r.returncode == 0, r.stderr
    out = (tmp_path / "GITHUB_OUTPUT").read_text(encoding="utf-8")
    verdict = re.search(r"verdict<<(end-\w+)\n(.+)\n\1\n", out)[2]
    assert verdict in bundle.BADGE and "reason<<" in out
    assert verdict in (tmp_path / "GITHUB_STEP_SUMMARY").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "freshness.json").read_text(encoding="utf-8"))["schemaVersion"] == 1
    assert action(tmp_path, BUNDLE=str(SAMPLE), FAIL_ON_RECOMPILE="true").returncode == int(verdict == "RECOMPILE")


@needs_data
def test_action_rejects_bad_input(tmp_path):
    for env in (dict(BUNDLE="$(touch hacked).shelf"), dict(), dict(BUNDLE=str(SAMPLE), FAIL_ON_RECOMPILE="maybe")):
        r = action(tmp_path, **env)
        assert r.returncode == 2 and "Traceback" not in r.stderr
    assert not (tmp_path / "hacked").exists()


def steps(doc):
    jobs = doc["jobs"].values() if "jobs" in doc else [doc["runs"]]
    return [s for j in jobs for s in j["steps"]]


FILES = [ROOT / "action.yml", *(ROOT / ".github" / "workflows").glob("*.yml")]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_workflow_files_parse_and_are_safe(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    for s in steps(doc):
        assert "${{" not in s.get("run", ""), "put values in env, never in shell code"
        if "uses" in s:
            assert re.search(r"@[0-9a-f]{40}$", s["uses"]), "pin actions to a commit"
    if "jobs" in doc:
        assert doc["permissions"] == {"contents": "read"}
        assert "pull_request_target" not in path.read_text(encoding="utf-8").replace("never `pull_request_target`", "")
        assert all("timeout-minutes" in j for j in doc["jobs"].values())


def test_ci_runs_the_same_command_as_the_action():
    doc = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    command = steps(doc)[-1]["run"]
    assert command in [s.get("run") for s in ci["jobs"]["action"]["steps"]]


def test_documented_workflow_parses():
    text = (ROOT / "docs" / "action.md").read_text(encoding="utf-8")
    doc = yaml.safe_load(re.search(r"```yaml\n(name:.*?)```", text, re.S)[1])
    inputs = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))["inputs"]
    used = next(s for s in steps(doc) if "shelflife" in s.get("uses", ""))["with"]
    assert set(used) == set(inputs)
