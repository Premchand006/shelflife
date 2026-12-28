"""Score Arena players. Needs only Python 3.12 or newer, nothing to install.

    python arena/score.py                       every player, practice season
    python arena/score.py my_player             one player and the starters
    python arena/score.py --season NAME         another season
    python arena/score.py --container           run players in Docker without a network, as on GitHub
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
STARTERS = ("always", "never", "history_rule", "today")
NAME = re.compile(r"[a-z0-9_]{1,40}")
SECONDS = 60  # for all of one player's decisions
BIG = 0.01  # one percentage point
IMAGE = "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
HISTORY = {"sx": "qubits", "read_0_as_1": "qubits", "read_1_as_0": "qubits", "cz": "links"}


def load(name):
    if not NAME.fullmatch(name):
        raise SystemExit(f"{name!r} is not a season name.")
    path = HERE / "seasons" / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"There is no season called {name}.")
    return json.loads(path.read_text(encoding="utf-8"))


def question(season, case):
    """What a player gets for one case. No chip, no date, nothing from after the day, no answer."""
    log, end = season["rates"][case["chip"]], case["day"] - season["rates"][case["chip"]]["first_day"] + 1
    used = {k: sorted({p for c in (case["old"], case["new"]) for kind in c for p in c[kind]
                       if ("-" in p) == (HISTORY[k] == "links")}, key=lambda p: [int(x) for x in p.split("-")])
            for k in HISTORY}
    return dict(history={k: {p: log[k][p][end - season["window"]:end] for p in used[k]} for k in HISTORY},
                old=case["old"], new=case["new"])


def stop(process, container):
    if container:
        subprocess.run(["docker", "kill", container], capture_output=True)
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()


def check_docker():
    """Stop here if Docker cannot run the image. Otherwise every player would be blamed for it."""
    try:
        ready = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0
    except OSError:
        raise SystemExit("--container needs Docker, and it is not installed.") from None
    if not ready:
        raise SystemExit(f"Docker is not running or does not have the image. Start it, then run: docker pull {IMAGE}")


def play(path, questions, seconds=SECONDS, container=False):
    """One player's answers, and what went wrong, if anything. Never raises because of the player."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for source, name in ((HERE / "runner.py", "runner.py"), (path, "player.py")):
            shutil.copyfile(source, Path(folder, name))
        os.chmod(folder, 0o755)
        name = f"arena-{uuid.uuid4().hex}" if container else None
        if container:
            command = ["docker", "run", "--rm", "-i", "--name", name, "--pull", "never", "--network", "none", "--read-only",
                       "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
                       "--memory", "512m", "--cpus", "1", "--pids-limit", "32", "-v", f"{folder}:/work:ro", "-w", "/work",
                       IMAGE, "python", "-I", "-S", "-B", "runner.py", "player.py"]
            env = None
        else:
            # -I and -S: no user settings and no installed packages, so scores match on every computer
            command = [sys.executable, "-I", "-S", "-B", "runner.py", "player.py"]
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH") if k in os.environ}
        process = subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
        answers, trouble = [], []

        def read():
            line = process.stdout.readline(2000)
            try:
                value = json.loads(line)
            except ValueError:
                value = None
            if isinstance(value, dict):
                trouble.append(str(value.get("error")))
            elif not line:
                trouble.append("the player's process ended early")
            return value

        def talk():
            try:
                if read() != "ready":
                    trouble.append("the player did not start")
                    return
                for q in questions:
                    process.stdin.write(json.dumps(q).encode() + b"\n")
                    process.stdin.flush()
                    value = read()
                    if type(value) is not bool:
                        trouble.append("the player did not answer True or False")
                        return
                    answers.append(value)
            except (OSError, ValueError):
                trouble.append("the player's process ended early")

        thread = threading.Thread(target=talk, daemon=True)
        thread.start()
        thread.join(seconds)
        late = thread.is_alive()
        stop(process, name)
        process.wait()
        thread.join(5)
        for pipe in (process.stdin, process.stdout):
            try:
                pipe.close()
            except OSError:
                pass
    if late:
        return None, f"took longer than {seconds} seconds"
    if trouble or len(answers) != len(questions):
        return None, " ".join((trouble or ["unknown problem"])[0].split())[:200]
    return answers, None


def score(season, answers):
    """Same measures as experiments/decide_test.py: percent of decisions, and points."""
    true = [c["true"] for c in season["cases"]]
    n, picked = len(true), [t for t, a in zip(true, answers) if a]
    return dict(average_gain=100 * sum(picked) / n, helped=100 * sum(t > BIG for t in picked) / n,
                hurt=100 * sum(t < -BIG for t in picked) / n, recompiles=100 * len(picked) / n)


def run(season, paths, seconds=SECONDS, container=False):
    questions, table = [question(season, c) for c in season["cases"]], []
    for path in paths:
        answers, problem = play(path, questions, seconds, container)
        # a player that fails scores as "always keep"
        table.append(dict(player=path.stem, problem=problem, **score(season, answers or [False] * len(questions))))
    return sorted(table, key=lambda r: (-r["average_gain"], r["hurt"], r["player"]))


def report(season, table):
    label = "" if season["ranked"] else " (practice, not ranked)"
    lines = [f"Season: {season['name']}{label}. {len(season['cases'])} decisions, "
             "replayed from real IBM calibration data.", "",
             "| Place | Player | Average gain, points | Helped | Hurt | Recompiles | Problem |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for k, r in enumerate(table, 1):
        # a player writes its own error text, so it goes in a code span, where no link or Markdown works
        problem = f"""`{re.sub(r"[^\w .,:;()'%/-]", "?", r["problem"])}`. Scored as always keep""" if r["problem"] else ""
        lines.append(f"| {k} | {r['player']} | {r['average_gain']:+.2f} | {r['helped']:.1f}% | {r['hurt']:.1f}% | "
                     f"{r['recompiles']:.1f}% | {problem} |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("player", nargs="*")
    p.add_argument("--season", default="practice")
    p.add_argument("--container", action="store_true")
    a = p.parse_args()
    names = [*a.player, *(s for s in STARTERS if s not in a.player)] if a.player else \
        sorted(x.stem for x in (HERE / "players").glob("*.py"))
    paths = [HERE / "players" / f"{n}.py" for n in names]
    for n, path in zip(names, paths):
        if not NAME.fullmatch(n) or not path.is_file():
            raise SystemExit(f"There is no player file arena/players/{n}.py.")
    season = load(a.season)
    if a.container:
        check_docker()
    print(report(season, run(season, paths, container=a.container)))


if __name__ == "__main__":
    main()
