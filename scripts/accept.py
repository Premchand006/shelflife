"""Acceptance checks for version 0.2. Prints one PASS or FAIL line for each, with the evidence.

    uv run python scripts/accept.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("experiments", "arena", "tests")]
read = lambda n: json.loads((ROOT / "results" / f"{n}.json").read_text(encoding="utf-8"))
PROTECTED = ("results", "data/processed")
OLD_TAGS = {"rules-locked": "37cf359dcc47588ff2d25d858f97b429a304f4fb",
            "rules-locked-2": "10cb013e650958978a54833d66fc54e151edf1bf",
            "v0.1.0": "4d1c30ff5b85d8500a6f2a8561b3d41bb8e1bf89"}
# section 4 of the plan: recompiles, helped, hurt, average gain
PLAN = {"always": (100, 34.3, 21.2, .67), "today": (92, 34.2, 20.2, .71), "rule": (28, 16.2, 2.2, .77),
        "perfect": (55, 34.3, 0, 1.67)}


def run(*command, **kw):
    kw = dict(cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800) | kw
    return subprocess.run([str(c) for c in command], **kw)


def shelflife(*args, **kw):
    return run(sys.executable, "-m", "shelflife.cli", *args, **kw)


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def tests():
    """Every test file, in 4 groups at the same time. The files do not depend on each other."""
    files = sorted((ROOT / "tests").glob("test_*.py"))
    with ThreadPoolExecutor(4) as pool:
        runs = list(pool.map(lambda k: run(sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *files[k::4]), range(4)))
    ends = [(r.stdout.strip() or r.stderr[-300:] or "no output").splitlines()[-1] for r in runs]
    need(all(r.returncode == 0 for r in runs), " | ".join(ends))
    return f"{sum(int(re.search(r'([0-9]+) passed', e)[1]) for e in ends)} passed in {len(files)} files ({' | '.join(ends)})"


def demo():
    start = time.perf_counter()
    r = shelflife("demo")
    seconds = time.perf_counter() - start
    need(r.returncode == 0 and seconds < 5, f"exit code {r.returncode}, {seconds:.1f} s")
    need(not r.stderr and "warning" not in r.stdout.lower(), f"it printed a warning: {r.stderr[:200]}")
    return f"{seconds:.1f} s, no warnings, {r.stdout.splitlines()[0]}"


def answer(program, folder, env=None):
    """`save` then `check` on the sample file, with any installed copy of shelflife."""
    out = Path(folder, "sample.shelf")
    r = run(*program, "save", ROOT / "examples" / "grover-5.qasm", "--chip", "ibm_kingston", "--day", 200, "-o", out, cwd=folder, env=env)
    need(r.returncode == 0, f"save failed: {r.stderr[-300:]}")
    r = run(*program, "check", out, "--day", 214, "--json", cwd=folder, env=env)
    need(r.returncode == 0, f"check failed: {r.stderr[-300:]}")
    a = json.loads(r.stdout)
    need(a["answer"] in ("KEEP", "RECOMPILE", "NOT SURE") and a["reason"], f"bad answer: {a}")
    return f"{a['answer']}: {a['reason']}"


def save_and_check():
    with tempfile.TemporaryDirectory() as folder:
        return answer([sys.executable, "-m", "shelflife.cli"], folder)


def wheel():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        for step in (("uv", "build", "--wheel", "--out-dir", folder / "dist", ROOT), ("uv", "venv", "--python", "3.12", folder / "env")):
            r = run(*step, cwd=folder)
            need(r.returncode == 0, r.stderr[-300:])
        file = next((folder / "dist").glob("*.whl"))
        python = folder / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        r = run("uv", "pip", "install", "--python", python, file, cwd=folder)
        need(r.returncode == 0, r.stderr[-300:])
        (folder / "data" / "processed").mkdir(parents=True)
        (folder / "data" / "processed" / "daily.parquet").write_bytes((ROOT / "data" / "processed" / "daily.parquet").read_bytes())
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV")} | {"SHELFLIFE_DATA": str(folder / "data")}
        where = run(python, "-c", "import shelflife; print(shelflife.__file__)", cwd=folder, env=env).stdout.strip()
        need("site-packages" in where and str(ROOT) not in where, f"it used {where}")
        return f"{file.name}, clean environment. {answer([python, '-m', 'shelflife.cli'], folder, env)}"


def tuning():
    t = read("decide_tuning")["tables"]["14"]["all"]
    need(t["decisions"] == 960, f"{t['decisions']} decisions")
    worst = 0
    for name, want in PLAN.items():
        got = [v["value"] for v in t["policies"][name].values()]
        need(round(got[0]) == want[0], f"{name} recompiles {got[0]}%, and the plan says {want[0]}%")  # whole percent there
        worst = max(worst, *(abs(a - b) for a, b in zip(got[1:], want[1:])))
    need(worst <= 0.2, f"largest difference {worst:.2f}")
    return (f"960 decisions, largest difference {worst:.2f} in helped, hurt and average gain. "
            "Recompile shares match in whole percent, as the plan gives them")


def lock():
    import decide_test
    need(not decide_test.lock_problem(), decide_test.lock_problem())
    need(decide_test.FINAL.exists(), "decide_final.json is missing")
    v = read("decide_final")["verdict"]
    need(v == decide_test.verdict(read("decide_final"), read("decide_locked")), "the saved verdict does not follow from the rows")
    return (f"tag and locked files intact. Pass mark on ibm_fez: {'PASSED' if v['passed'] else 'NOT PASSED'} "
            f"(hurt {v['hurt_rule']:.2f}% against {v['hurt_always']:.2f}%, limit half; "
            f"average gain {v['gain_rule']:.3f} against {v['gain_always']:.3f}, limit 0.25 below)")


def protected():
    for tag, commit in OLD_TAGS.items():
        need(run("git", "rev-parse", f"refs/tags/{tag}").stdout.strip() == commit, f"the tag {tag} has moved")
    files = run("git", "ls-tree", "-r", "--name-only", "v0.1.0", "--", *PROTECTED).stdout.splitlines()
    changed = run("git", "diff", "--name-only", "--diff-filter=a", "v0.1.0", "--", *PROTECTED)
    need(files and changed.returncode == 0 and not changed.stdout.strip(), f"changed: {changed.stdout}{changed.stderr}")
    return f"{len(files)} files unchanged since v0.1.0, and the 3 old tags have not moved"


def game():
    files = [p for p in (ROOT / "docs" / "play").rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files)
    outside = [p.name for p in files if re.search(r"https?:|(?<!:)//[a-z0-9-]+\.[a-z]", p.read_text(encoding="utf-8"))]
    need(files and size < 200_000 and not outside, f"{size} bytes, outside addresses in {outside}")
    return f"{len(files)} files, {size // 1000} KB, no outside address"


def arena():
    import score
    season = score.load("practice")
    with tempfile.TemporaryDirectory() as folder:
        broken = Path(folder, "broken.py")
        broken.write_text("def decide(history, old, new):\n    raise RuntimeError('broken on purpose')\n", encoding="utf-8")
        table = {r["player"]: r for r in score.run(season, [*(ROOT / "arena" / "players" / f"{n}.py" for n in score.STARTERS), broken])}
    want = read("decide_tuning")["tables"]["14"]["all"]["policies"]
    for name in score.STARTERS:
        r, w = table[name], want[{"history_rule": "rule"}.get(name, name)]
        need(r["problem"] is None and abs(r["average_gain"] - w["average_gain"]["value"]) < 0.006, f"{name}: {r}")
    need(table["broken"]["problem"] and table["broken"]["recompiles"] == 0, str(table["broken"]))
    return "starters match the tuning table, and the broken one scored as always keep: " + ", ".join(
        f"{n} {r['average_gain']:+.2f}" for n, r in table.items())


def links():
    import test_site
    count, bad = test_site.broken_links()
    need(count and not bad, f"broken: {bad}")
    return f"{count} local links work"


def readme():
    import test_site
    test_site.test_result_table_in_the_readme_matches_the_final_run()
    return "6 policies and 4 measures with their ranges match results/decide_final.json"


CHECKS = [("Full test suite", tests), ("Quick, quiet demo", demo), ("save then check", save_and_check),
          ("Wheel in a clean environment", wheel), ("Tuning matches section 4", tuning), ("Lock and final run", lock),
          ("Old results and data unchanged", protected), ("Game files", game), ("Arena", arena), ("Local links", links),
          ("README result table", readme)]


def attempt(check):
    try:
        return "PASS", check()
    except Exception as exc:  # a check that breaks is a check that fails
        return "FAIL", f"{type(exc).__name__}: {exc}"


def main():
    timed = attempt(demo)  # alone, because it is timed
    failed = 0
    with ThreadPoolExecutor(4) as pool:
        results = [None if check is demo else pool.submit(attempt, check) for _, check in CHECKS]
        for k, ((name, _), result) in enumerate(zip(CHECKS, results), 1):
            word, evidence = result.result() if result else timed
            failed += word == "FAIL"
            print(f"{word} {k:>2}. {name}: {' '.join(str(evidence).split())}", flush=True)
    print(f"{len(CHECKS) - failed} of {len(CHECKS)} checks passed.")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
